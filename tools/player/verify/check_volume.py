"""Check tools/player/volume.py (A-H010: volume index / "velocity", lock 4, LFO term) against the real 1.60 routines.

S  static: instruction assertions on the path PPM slot-4 receiver 0x156f48 -> PPM trigger-apply 0x15f5cc / FULL start
   0x15edec -> PlayerUnit setVolumeIndex 0x1642a4 (PU+0x19c) -> Amplifier stage 0x167924 -> Lfo2velo 0x16435c ->
   Amplifier trigger c97dc (0x3492f8, +0xb8), the LFO setter 0x1642ac and setVelocity_PUnit 0x1641d0.
E  emulation: the real PlayerUnit (ctor 0x162f10, prepareToPlay 0x166338, render 0x167c00) with the real PPM, Amplifier
   and Scratch engine (published rig tools/seq/verify/H011_voice_trigger.PlayerRig); per-block events call the real
   setters (0x156f48, 0x1642a4, 0x1641d0, 0x1642ac) and PPM slot 3; the TrackUnit buffer is compared with volume.run
   as raw float32 bits on every frame, L and R, and the latched Amplifier +0x80 is read back after every block.
   Alternatives (ALT) must each fail on >= 1 case. --plant a|b|c|d applies a deliberate model error that must make the
   check exit non-zero (a: clamp 0..126; b: LFO term ignored; c: velocity curve (v/127)^2 applied on top of a lock;
   d: bVelocityEffective = 0 makes the player ignore lock 4; e: idx-4 apply on every non-zero trigger type; f: LFO
   negative floor -128).
   Write watches log the PC of every write to PU+0x19c, PU+0xd4, Amplifier +0x80 and +0xb8; the set of writers must be
   {0x1642a4, 0x1641f8, 0x164300, 0x167ac8 / 0x167b60, 0xc9814}.

Rig stand-ins (disclosed): reader (synthetic sample) with length 2,000,000 frames (module constant H.LEN);
AmpEnvelopeData / PlaybackData switchables (volumeIndex +0x40 and bVelocityEffective +0x45 written directly, as a UI
edit would); tempo provider; PlayerUnit+0xf8 task dispatcher whose vt+8 returns the stubbed pthread_self id (direct
setter paths); the LFO processor is not run: its output is applied through the real 0x1642ac. Inputs: your own 1.60
EP085_Main_R (SP16_APP) and SP16_LIBDIR. Nothing is written unless --out is given.

Run from the repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib .venv/bin/python tools/player/verify/check_volume.py \
      [--plant a|b|c|d] [--frozen experiments/<id>/heldout_frozen.json] [--out report.json]
"""
import argparse, hashlib, json, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import unicorn as U                                            # noqa: E402
import unicorn.arm_const as UA                                 # noqa: E402
import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from standins import fake_obj, THREAD                          # noqa: E402
import volume as VO                                            # noqa: E402

EMPTY = VO.EMPTY
FAILS = []


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    # PPM slot-4 receiver: idx 4 -> +0x68 value, +0x6c flag
    0x156f48: "cmp r2, #4", 0x156f68: "str r3, [r0, #0x68]", 0x156f70: "strb r3, [r0, #0x6c]",
    # PPM trigger-apply 0x15f5cc: flag check, EMPTY check, lock -> 0x1642a4; fallback AmpEnvelopeData +0x40; flag cleared
    0x15f6ec: "ldrb r3, [r4, #0x6c]", 0x15f6f8: "ldr r1, [r4, #0x68]", 0x15f6fc: "cmn r1, #0x8000",
    0x15f708: "bl #0x1642a4", 0x15f6ac: "ldrb r3, [r3, #0x46]", 0x15f6b8: "tst r5, #1", 0x15f6c0: "cmp sb, #0",
    0x15f670: "andeq sb, r5, #4", 0x15f684: "bne #0x15f788", 0x15f71c: "cmp fp, #0", 0x15f81c: "ldr r1, [r3, #0x40]", 0x15f820: "b #0x15f704", 0x15f640: "strb r3, [r4, #0x6c]",
    # FULL voice start 0x15edec: the same selection
    0x15ee3c: "ldrb r3, [r4, #0x6c]", 0x15ee4c: "cmn r1, #0x8000", 0x15ee58: "bl #0x1642a4",
    0x15f184: "ldr r1, [r3, #0x40]", 0x15f18c: "bl #0x1642a4",
    # PlayerUnit setters
    0x1642a4: "str r1, [r0, #0x19c]", 0x1641f8: "streq r6, [r5, #0x19c]", 0x164294: "mov r3, r0",
    0x1642a0: "b #0x1641d0", 0x1642e0: "vmul.f32 s15, s16, s15", 0x1642e8: "vcvt.s32.f32 s15, s15",
    0x1642f8: "cmp r3, #0x7f", 0x1642fc: "movge r3, #0x7f", 0x164338: "mvn r3, #0x7e", 0x164300: "str r3, [r4, #0xd4]",
    # Lfo2velo 0x16435c
    0x16435c: "cmp r1, #0x7f", 0x164370: "ldr r0, [r5, #0xd4]", 0x164374: "add r4, r4, r0", 0x164378: "cmp r4, #0x7f",
    0x16437c: "movlt r0, r4", 0x164380: "movge r0, #0x7f", 0x164384: "bic r0, r0, r0, asr #31",
    # Amplifier stage 0x167924: the two trigger paths read PU+0x19c, call Lfo2velo, store +0x80, then c97dc
    0x167ab0: "ldr r1, [r4, #0x19c]", 0x167abc: "bl #0x16435c", 0x167ac8: "str r0, [r6, #0x80]", 0x167ad0: "bl #0xc97dc",
    0x167b48: "ldr r1, [r4, #0x19c]", 0x167b54: "bl #0x16435c", 0x167b60: "str r0, [r8, #0x80]", 0x167b68: "bl #0xc97dc",
    0x1679e0: "ldr r1, [r4, #0x19c]", 0x167a10: "bl #0x16435c", 0x167a18: "str r0, [sl, #0x80]",
    # Amplifier trigger c97dc: +0x80 -> 0x3492f8 -> f64 -> +0xb8
    0xc97f4: "ldr r0, [r0, #0x80]", 0xc97f8: "bl #0x3492f8", 0xc9814: "vstr d16, [r4, #0xb8]",
}
LIT_127 = 0x16434c


def static(im):
    print("== S static (%d instruction assertions)" % len(S_INS))
    bad = []
    for a, want in sorted(S_INS.items()):
        ins = im.disasm(a, a + 4); got = ("%s %s" % (ins[0].mnemonic, ins[0].op_str)) if ins else None
        if got != want: bad.append((hex(a), got, want))
    for b in bad: print("  mismatch %s: got %r want %r" % b)
    check(not bad, "S: %d instruction assertions, %d mismatches" % (len(S_INS), len(bad)))
    v = struct.unpack("<f", struct.pack("<I", im.u32(LIT_127)))[0]
    check(v == 127.0, "S: 0x1642ac scale literal 0x%x = %r" % (LIT_127, v))
    names = {0x84b300: "void PlayerUnit::setVelocityNorm_lfo(float)", 0x84b330: "int PlayerUnit::Lfo2velo(int)",
             0x84b6c0: "*ZN10PlayerUnit17setVelocity_PUnitEiE4Task"}
    for a, s in names.items():
        check(im.cstr(a) == s, "S: string 0x%x = %r" % (a, s))


# ------------------------------------------------------------------------------------------------ cases
E = {"attack": 0, "hold": 127, "release": 0, "volume": 100}


def C(name, sched, nblk=4, **env):
    return {"name": name, "env": dict(E, **env), "nblk": nblk, "sched": sched}


def T0(*pre):
    return {0: [list(p) for p in pre] + [["trig", 0, 15]]}


def main_cases():
    cs = []
    for v in (0, 1, 8, 9, 14, 15, 19, 20, 64, 100, 126, 127, 128, 200, -1, -5, 1000, -1000):
        cs.append(C("default_%d" % v, T0(), volume=v))
    for x in (0.5, -0.5, 1.0, -1.0, 0.25, -0.1, 1 / 3.0, 1.5, -2.0, 0.0078, -0.0078):
        cs.append(C("lfo_%g_def100" % x, T0(["lfo", x])))
    cs.append(C("lfo_0.2_def10", T0(["lfo", 0.2]), volume=10))
    cs.append(C("lfo_-0.2_def10", T0(["lfo", -0.2]), volume=10))
    for d in (100, 30):
        for L in (0, 1, 64, 127, 37, 90, EMPTY, 200, -3):
            cs.append(C("lock_%d_def%d" % (L, d), T0(["lock4", L]), volume=d))
    cs.append(C("lock120_lfo0.1", T0(["lock4", 120], ["lfo", 0.1])))
    cs.append(C("lock5_lfo-0.1", T0(["lock4", 5], ["lfo", -0.1])))
    for ve in (0, 1):
        cs.append(C("velo_eff%d_lock64" % ve, T0(["lock4", 64]), velo_eff=ve))
        cs.append(C("velo_eff%d_nolock" % ve, T0(), velo_eff=ve))
    cs.append(C("setvel10_before_trig", T0(["setvel", 10])))
    cs.append(C("pu19c10_before_trig", T0(["pu19c", 10])))
    # mid-voice changes (hold infinite: the voice sounds for the whole case)
    cs.append(C("mid_pu19c", {0: [["trig", 0, 15]], 3: [["pu19c", 20]], 6: [["trig", 13, 15]]}, nblk=9))
    cs.append(C("mid_setvel", {0: [["trig", 0, 15]], 3: [["setvel", 20]], 6: [["trig", 13, 15]]}, nblk=9))
    cs.append(C("mid_amp40", {0: [["trig", 0, 15]], 3: [["amp40", 20]], 6: [["trig", 13, 15]]}, nblk=9))
    cs.append(C("mid_lfo", {0: [["trig", 0, 15]], 3: [["lfo", -0.6]], 6: [["trig", 13, 15]]}, nblk=9))
    cs.append(C("lock_once", {0: [["lock4", 5], ["trig", 0, 15]], 3: [["trig", 7, 15]]}, nblk=6))
    cs.append(C("lock_then_release", {0: [["trig", 0, 15]], 2: [["lock4", 40], ["trig", 3, 0]],
                                      4: [["trig", 9, 15]]}, nblk=7, release=20))
    cs.append(C("envonly_lock50", {0: [["trig", 0, 15]], 3: [["lock4", 50], ["trig", 21, 11]]}, nblk=7, attack=4))
    cs.append(C("pu19c_between_apply_and_amp", {0: [["trig", 0, 15]], 3: [["trig", 40, 15]], 4: [["pu19c", 3]]},
                nblk=7))
    cs.append(C("amp40_between_apply_and_amp", {0: [["trig", 0, 15]], 3: [["trig", 40, 15]], 4: [["amp40", 3]]},
                nblk=7))
    # A-H010 round 2: types without the idx-4 apply after a deferred Amplifier trigger (critic C2), LFO floor -127
    dfr = {0: [["trig", 0, 15]], 3: [["trig", 40, 15]]}
    cs.append(C("defer_then_t8_lock5", {**dfr, 4: [["lock4", 5], ["trig", 0, 8]]}, nblk=7))
    cs.append(C("defer_then_t10_amp40", {**dfr, 4: [["amp40", 7], ["trig", 0, 10]]}, nblk=7))
    cs.append(C("defer_then_t11_rt0_lock5", {**dfr, 4: [["lock4", 5], ["trig", 0, 11]]}, nblk=7,
                bRetriggerMode=0))
    cs.append(C("defer_then_t2_lock5", {**dfr, 4: [["lock4", 5], ["trig", 0, 2]]}, nblk=7))
    cs.append(C("lock250_lfo-1.5", T0(["lock4", 250], ["lfo", -1.5])))
    cs.append(C("release_lock70", {0: [["lock4", 70], ["trig", 0, 15]]}, nblk=8, attack=6, hold=20, release=30))
    return cs


def heldout_cases():                   # verbatim copy of experiments/A-H010-velocity-volume-160-20261216/heldout_cases.py
    return [
        {"name": "ho_def57_lfo0.77", "env": dict(E, volume=57), "nblk": 5,
         "sched": {0: [["lfo", 0.77], ["trig", 3, 15]]}},
        {"name": "ho_def3_lock119_lfo-0.9", "env": dict(E, volume=3, attack=9), "nblk": 6,
         "sched": {0: [["lfo", -0.9], ["lock4", 119], ["trig", 17, 15]]}},
        {"name": "ho_lfo_between_dispatch_and_amp", "env": dict(E, volume=90), "nblk": 8,
         "sched": {0: [["trig", 0, 15]], 3: [["lfo", 0.1], ["trig", 50, 15]], 4: [["lfo", -0.3]]}},
        {"name": "ho_def126_lfo0.008", "env": dict(E, volume=126), "nblk": 4,
         "sched": {0: [["lfo", 0.008], ["lock4", EMPTY], ["trig", 0, 15]]}},
        {"name": "ho_envonly_lock13", "env": dict(E, volume=110, attack=4), "nblk": 8,
         "sched": {0: [["trig", 0, 15]], 3: [["lock4", 13], ["trig", 21, 11]]}},
        {"name": "ho_def-5_lfo0.2", "env": dict(E, volume=-5), "nblk": 4,
         "sched": {0: [["lfo", 0.2], ["trig", 0, 15]]}},
    ]


HELDOUT_SHA256 = "b557d6f8712439c7da648bebd8995f71aaa1cd03704b899827a06d4e322a9225"


# ------------------------------------------------------------------------------------------------ rig
def f32bits(x): return struct.unpack("<I", struct.pack("<f", x))[0]


class VolRig:
    def __init__(self):
        H.LEN = 2_000_000                                      # stand-in reader length (disclosed)
        self.p = p = H.PlayerRig(); e = self.e = p.e
        e.w32(p.pu + 0xf8, fake_obj(e, "VolDispChk", {2: lambda em: em.setr(0, THREAD)}))
        self.amp = e.u32(p.pu + 0x100); self.wlog = []
        W = {p.pu + 0x19c: "PU+0x19c", p.pu + 0xd4: "PU+0xd4", self.amp + 0x80: "Amp+0x80", self.amp + 0xb8: "Amp+0xb8"}
        def hw(uc, acc, addr, size, val, ud):
            for a in range(addr, addr + size):
                if a in W: self.wlog.append((W[a], uc.reg_read(UA.UC_ARM_REG_PC))); break
        for a in W: e.uc.hook_add(U.UC_HOOK_MEM_WRITE, hw, begin=a, end=a + 3)

    def run(self, c):
        p, e = self.p, self.e; env = c["env"]
        p.set_env({"attack": env["attack"] / 127.0, "release": env["release"] / 127.0, "volume": env["volume"],
                   "bRetriggerMode": env.get("bRetriggerMode", 1), "start": 0})
        e.wr(p.amp + 0x30, struct.pack("<d", env.get("hold", 127) / 127.0))
        e.wr(p.amp + 0x45, bytes([env.get("velo_eff", 1)]))
        e.call(0x1643ac, p.pu, 0); e.call(0x16450c, p.pu, 0)
        p.snapshot("case"); p.restore("case")
        self.wlog = []; raw = bytearray(); x80 = []
        for b in range(c["nblk"]):
            for ev in c["sched"].get(b, []):
                k = ev[0]
                if k == "amp40": e.wr(p.amp + 0x40, struct.pack("<i", ev[1]))
                elif k == "amp45": e.wr(p.amp + 0x45, bytes([ev[1]]))
                elif k == "lock4": e.call(0x156f48, p.ppm, 0, 4, ev[1] & 0xffffffff)
                elif k == "pu19c": e.call(0x1642a4, p.pu, ev[1] & 0xffffffff)
                elif k == "setvel": e.call(0x1641d0, p.pu, ev[1] & 0xffffffff)
                elif k == "lfo": e.call(0x1642ac, p.pu, f32bits(ev[1]))
                elif k == "trig": p.dispatch(ev[1], ev[2])
            f, r = p.render(); raw += H.bits(f)
            x80.append(struct.unpack("<i", e.rd(self.amp + 0x80, 4))[0])
        return bytes(raw), x80, set(pc for _, pc in self.wlog)


# ------------------------------------------------------------------------------------------------ model side
class Trace(VO.Player):
    """volume.Player that records the latched index at every Amplifier trigger (compared with the +0x80 readback)."""
    def trigger_gain(self):
        self.last80 = VO.lfo2velo(self.pu19c, self.lfo, self.alt); return super().trigger_gain()


def model(c, alt=None):
    p = Trace(VO.model_env(c["env"]), 0, alt=alt); p.last80 = 0; out = bytearray(); x80 = []
    for b in range(c["nblk"]):
        for ev in c["sched"].get(b, []): p.event(ev)
        for fr in p.render(): out += struct.pack("<ff", *fr)
        x80.append(p.last80)
    return bytes(out), x80


ALTS = {"volume read every block (not latched)": {"per_block": True}, "no clamp on the sum": {"no_clamp": True},
        "lock multiplies the track volume": {"lock_multiplies": True}, "LFO term ignored": {"lfo_ignored": True}}
PLANTS = {"a": ("clamp 0..126", {"clamp126": True}), "b": ("LFO term ignored", {"lfo_ignored": True}),
          "c": ("velocity curve (v/127)^2 on top of a lock", {"velocity_curve": True}),
          "d": ("bVelocityEffective = 0 ignores lock 4", {"velocity_gate": True}),
          "e": ("idx-4 apply on every non-zero trigger type", {"apply_every": True}),
          "f": ("LFO negative floor -128", {"lfo_floor128": True})}
WRITERS = {0x1642a4, 0x1641f8, 0x164300, 0x167ac8, 0x167b60, 0xc9814}


def first_diff(x, y):
    if x == y: return None
    return next((k for k in range(min(len(x), len(y)) // 8) if x[8 * k:8 * k + 8] != y[8 * k:8 * k + 8]), min(len(x), len(y)) // 8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", choices=sorted(PLANTS)); ap.add_argument("--frozen"); ap.add_argument("--out")
    a = ap.parse_args()
    im = VO.load_tables()
    static(im)
    ho = heldout_cases()
    dg = hashlib.sha256(json.dumps(ho, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    check(dg == HELDOUT_SHA256, "held-out case list digest %s (frozen in the A-H010 experiment)" % dg[:16])
    frozen = json.load(open(a.frozen)) if a.frozen else None
    cs = main_cases() + ho
    plant = PLANTS[a.plant][1] if a.plant else None
    print("== E emulation: %d cases (%d held-out)%s" % (len(cs), len(ho), (" with PLANTED error (%s): %s" % (
        a.plant, PLANTS[a.plant][0])) if a.plant else ""))
    rig = VolRig(); rows = []; altfail = {k: 0 for k in ALTS}; writers = set(); t0 = time.time()
    for c in cs:
        raw, x80, w = rig.run(c); writers |= w
        mraw, mx80 = model(c, plant)
        d = first_diff(raw, mraw); sha = hashlib.sha256(raw).hexdigest()
        fz = ""
        if frozen and c["name"] in frozen["cases"]:
            ok = frozen["cases"][c["name"]]["sha256"] == sha
            fz = " frozen-hash %s" % ("match" if ok else "MISMATCH")
            if not ok: FAILS.append("frozen " + c["name"])
        nz = sum(1 for k in range(len(raw) // 8) if raw[8 * k:8 * k + 8] != b"\0" * 8)
        rows.append({"name": c["name"], "frames": len(raw) // 8, "nonzero": nz, "first_diff": d, "x80": x80, "sha256": sha})
        check(d is None and x80 == mx80, "%-30s %4d frames (%4d non-zero) +0x80 %s %s%s" % (
            c["name"], len(raw) // 8, nz, sorted(set(x80)), "bit-exact" if d is None else "first diff at frame %d" % d,
            ("" if x80 == mx80 else " +0x80 MISMATCH model %s" % sorted(set(mx80))) + fz))
        if not a.plant:
            for k, alt in ALTS.items():
                if first_diff(raw, model(c, alt)[0]) is not None: altfail[k] += 1
    print("  (%.0f s)" % (time.time() - t0))
    check(writers <= WRITERS and {0x1642a4, 0x167ac8, 0xc9814} <= writers,
          "W: writers of PU+0x19c/PU+0xd4/Amp+0x80/Amp+0xb8 seen: %s" % sorted(hex(x) for x in writers))
    if not a.plant:
        print("== ALT alternative laws on the same emulator output (each must fail on >= 1 case)")
        for k, n in altfail.items(): check(n > 0, "ALT %-40s fails on %d / %d cases" % (k, n, len(cs)))
        by = {r["name"]: r["sha256"] for r in rows}
        check(by["velo_eff0_lock64"] == by["velo_eff1_lock64"] and by["velo_eff0_nolock"] == by["velo_eff1_nolock"],
              "V: bVelocityEffective (AmpEnvelopeData +0x45) 0 vs 1: emulator output bit-identical")
        check(by["setvel10_before_trig"] == by["default_100"] == by["pu19c10_before_trig"],
              "V: setVelocity_PUnit / 0x1642a4 before a trigger is overwritten by the trigger-apply (== default_100)")
    if a.out: json.dump({"rows": rows, "alt": altfail, "plant": a.plant, "fails": FAILS}, open(a.out, "w"), indent=1)
    print("RESULT: %s (%d failures)" % ("PASS" if not FAILS else "FAIL", len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
