"""Check tools/player/envelope.py (A-H009: Amplifier curves, hold, release, volume) against the real 1.60 routines.

S  static: instruction assertions on the envelope path (PlayerUnit amp render 0x167924 -> Amplifier setters c8b2c /
   c8d50 / c8eb8 -> trigger c97dc -> render c9068 -> attack c862c / hold c87b0 / release c8894; curve setters 0x1643ac /
   0x16450c and their PPM callers 0x158620 / 0x158454), then the envelope tables, scales and volume literals are read
   from your app and the model's derived values (steps, counts, gains) are printed.
E  emulation: the real PlayerUnit (ctor 0x162f10, prepareToPlay 0x166338, render 0x167c00) with the real PPM, Amplifier and
   Scratch engine (published rig tools/seq/verify/H011_voice_trigger.PlayerRig), a FULL step at offset 0 (and a RELEASE
   step where the case has one); the TrackUnit buffer after every render is compared with envelope.run as raw float32
   bits on every frame, L and R, until after the voice is silent. The same emulator output is also compared with the
   alternative laws (ALT), which must each fail on at least one case.
   --plant a|b|c applies a deliberate model error (a: attack/release curve settings swapped; b: hold one sample short;
   c: volume segment 15..19 extended to index 20), which must make the check exit non-zero.

Rig stand-ins (disclosed): reader (synthetic sample voice_trigger.src_sample) and its length raised to 2,000,000 frames
by setting the rig's module constant H.LEN before the rig is built; AmpEnvelopeData / PlaybackData switchables; tempo
provider; PlayerUnit+0xf8 task dispatcher whose vt+8 returns the stubbed pthread_self id, so the curve setters take their
direct path 0x164460 / 0x1645c0 (asserted). Inputs: your own 1.60 EP085_Main_R (SP16_APP) and SP16_LIBDIR, as for
tools/seq/verify. No firmware bytes or emulator output are written unless you pass --out (a JSON report).

Run from the repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib .venv/bin/python tools/player/verify/check_envelope.py [--quick] [--plant a|b|c]
"""
import argparse, hashlib, json, math, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from standins import fake_obj, THREAD                          # noqa: E402
import envelope as EV                                          # noqa: E402

LONG = 2_000_000
FAILS = []


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    # PlayerUnit render 0x167c00: voice render into PU+0x108, then the Amplifier render in place on the same buffer
    0x167d24: "ldr r1, [r4, #0x108]", 0x167d2c: "bl #0x167710", 0x167d40: "ldr r1, [r4, #0x108]", 0x167d48: "bl #0x167924",
    0x167a74: "bl #0xc8b2c", 0x167a90: "bl #0xc8d50", 0x167aac: "bl #0xc8eb8", 0x167ad0: "bl #0xc97dc",
    0x167af0: "b #0xc9068",
    0xc90a0: "ldr r3, [r4, #0x110]", 0xc90a8: "ldrls pc, [pc, r3, lsl #2]", 0xc91dc: "bl #0xc862c",
    0xc9174: "bl #0xc87b0", 0xc941c: "bl #0xc8894", 0xc90dc: "bl #0xc8a68",
    # attack: curve test (+0x98 == 0 or +0x11b), linear f32(d), cubic 1 - (e*e)*e with e = 1 - d (vmls.f64, not fused)
    0xc8634: "ldr ip, [r0, #0x98]", 0xc8644: "cmp ip, #0", 0xc8668: "ldrb ip, [r0, #0x11b]",
    0xc8684: "vadd.f64 d16, d16, d19", 0xc86a4: "vcvt.f32.f64 s15, d16", 0xc86d4: "vmul.f32 d20, d20, d17",
    0xc86d8: "vmul.f32 d20, d20, d18", 0xc8744: "vsub.f64 d17, d22, d16", 0xc8770: "vmul.f64 d20, d17, d17",
    0xc8778: "vmls.f64 d23, d20, d17", 0xc877c: "vcvt.f32.f64 s15, d23",
    # hold: +0x90 infinite flag, counter +0xf0 against +0xec, end flag +0x118
    0xc87b4: "ldrb ip, [r0, #0x90]", 0xc87c4: "ldr r4, [r0, #0xf0]", 0xc87c8: "ldr r7, [r0, #0xec]",
    0xc888c: "strb r3, [r0, #0x118]",
    # release: +0x91 infinite flag, +0x9c curve, linear / cubic (d*d)*d, products g, c0, vol
    0xc88a4: "ldrb ip, [r0, #0x91]", 0xc8940: "ldr ip, [r0, #0x9c]", 0xc8978: "vsub.f64 d16, d16, d20",
    0xc89a0: "vcvt.f32.f64 s15, d16", 0xc8a20: "vmul.f64 d17, d16, d16", 0xc8a24: "vmul.f64 d17, d16, d17",
    0xc8a30: "vmul.f32 d21, d21, d17", 0xc8a34: "vmul.f32 d21, d21, d18", 0xc8a38: "vmul.f32 d21, d21, d19",
    # index 127 flags (hold c8d50 / release c8eb8)
    0xc8da0: "sub r1, r2, #0x7f", 0xc8da8: "str r2, [r4, #0x88]", 0xc8db0: "strb r3, [r4, #0x90]",
    0xc8f08: "sub ip, r2, #0x7f", 0xc8f10: "str r2, [r4, #0x8c]", 0xc8f18: "strb r3, [r4, #0x91]",
    # trigger c97dc: volume, attack steps, hold count (counter reset), release steps max(., +0x130), flags cleared
    0xc97f8: "bl #0x3492f8", 0xc9814: "vstr d16, [r4, #0xb8]", 0xc9880: "bl #0x348898", 0xc98a0: "str r0, [r4, #0xd4]",
    0xc99e4: "bl #0x348c08", 0xc99f4: "str r3, [r4, #0xf0]", 0xc99fc: "str r0, [r4, #0xec]", 0xc9a08: "bl #0x348f80",
    0xc997c: "ldr r2, [r4, #0x130]", 0xc9994: "strgt r2, [r4, #0xf4]", 0xc99a4: "strb r3, [r4, #0x11b]",
    0xc99a8: "strb r3, [r4, #0x11c]",
    # table readers
    0x348898: "movw r3, #0x8a08", 0x3488a8: "vldr s14, [r3, #0x240]", 0x3488a4: "vldr s15, [pc, #0x24]",
    0x348c18: "add r3, r3, #0x440", 0x348c14: "vldr s15, [pc, #0x24]",
    0x348f90: "add r3, r3, #0x440", 0x348f8c: "vldr s15, [pc, #0x24]",
    0x349338: "vmla.f32 s15, s13, s14", 0x349318: "cmp r0, #0x7e", 0x349310: "cmp r0, #0x13",
    0x349308: "cmp r0, #0xe", 0x349300: "cmp r0, #8",
    # curve setters (direct path) and their PPM callers (0 = "Linear", 1 = "Curve")
    0x164478: "str r6, [r3, #0x98]", 0x16448c: "strb r2, [r3, #0x11b]", 0x1645d4: "str r6, [r3, #0x9c]",
    0x1645ec: "strb r2, [r3, #0x11c]", 0x1586e0: "mov r1, #0", 0x1586e4: "bl #0x1643ac", 0x15868c: "mov r1, #1",
    # default Amplifier ctor: CLOSE = 44, 1/44 literal; curve defaults 0
    0xc860c: "mov r3, #0x2c", 0xc8610: "str r3, [r4, #0x130]", 0xc85d0: "str ip, [r4, #0x134]",
    0xc8570: "movw ip, #0x2e8c", 0xc8578: "movt ip, #0x3cba",
}


def static(im):
    print("== S static (%d instruction assertions)" % len(S_INS))
    bad = []
    for a, want in sorted(S_INS.items()):
        ins = im.disasm(a, a + 4); got = ("%s %s" % (ins[0].mnemonic, ins[0].op_str)) if ins else None
        if got != want: bad.append((hex(a), got, want))
    for b in bad: print("  mismatch %s: got %r want %r" % b)
    check(not bad, "S: %d instruction assertions, %d mismatches" % (len(S_INS), len(bad)))
    T = EV.TABLES
    check(T["atk_scale"] == T["hold_scale"] == T["rel_scale"] == 5512.5, "S: scales 0x3488d0/0x348c40/0x348fb8 = 5512.5 (44100/8)")
    rng = [struct.unpack("<II", bytes(im.data[im.off(a):im.off(a) + 8])) for a in (0x348888, 0x348f70)]
    check(rng == [(0, 128), (0, 128)], "S: index ranges 0x348878 / 0x348f64 -> (0, 128): idx = rint(norm*127)")
    check(struct.unpack("<f", struct.pack("<I", 0x3cba2e8c))[0] == EV.VT.INV_CLOSE,
          "S: Amplifier +0x134 literal 0x3cba2e8c (movw/movt above) == f32(1/44)")
    print("  derived: attack idx 0/1/64/127 -> N = %s; hold idx 0/1/126 -> H = %s; release idx 0/1/126 -> R = %s" % (
        [EV.attack_steps(i) for i in (0, 1, 64, 127)], [EV.hold_count(i) for i in (0, 1, 126)],
        [EV.release_steps(i) for i in (0, 1, 126)]))
    v100 = struct.unpack("<I", struct.pack("<f", EV.volume(100)))[0]
    check(v100 == 0x3f43b8ee, "S: volume(100) = 0x%08x (A-F005/A-F008 PU factor 0x3f43b8ee)" % v100)


# ------------------------------------------------------------------------------------------------ cases
def C(name, a, h, r, v, ac, rc, rel_at=None, tail=6):
    return {"name": name, "a": a, "h": h, "r": r, "v": v, "ac": ac, "rc": rc, "rel_at": rel_at, "tail": tail}


def main_cases():
    cs = []
    for ac in (0, 1):
        for a in (0, 64, 127): cs.append(C("atk_c%d_i%d" % (ac, a), a, a and 5, 20, 100, ac, 0))
    for rc in (0, 1):
        for r in (0, 64, 126): cs.append(C("rel_c%d_i%d" % (rc, r), 10, 3, r, 100, 0, rc))
    cs.append(C("both_c1_a30_r30", 30, 0, 30, 110, 1, 1)); cs.append(C("both_c1_a1_r1", 1, 0, 1, 127, 1, 1))
    for h in (0, 1, 40, 126): cs.append(C("hold_i%d" % h, 4, h, 12, 100, 0, 0))
    cs.append(C("hold_lt_atk", 20, 10, 8, 100, 1, 1)); cs.append(C("hold_eq_atk", 6, 6, 8, 100, 0, 0))
    cs.append(C("hold_inf_rel", 3, 127, 9, 100, 0, 1, rel_at=(40, 17)))
    cs.append(C("hold_inf_rel_c", 3, 127, 9, 100, 1, 0, rel_at=(5, 63)))
    cs.append(C("rel_inf", 5, 2, 127, 100, 0, 0, tail=60)); cs.append(C("rel_inf_c", 5, 2, 127, 90, 1, 1, tail=60))
    cs.append(C("rel_in_atk_c0", 40, 127, 12, 100, 1, 0, rel_at=(30, 5)))
    cs.append(C("rel_in_atk_c1", 40, 127, 12, 100, 1, 1, rel_at=(30, 5)))
    for v in (0, 1, 8, 9, 14, 15, 19, 20, 64, 100, 126, 127): cs.append(C("vol_%d" % v, 2, 1, 2, v, 0, 0))
    cs.append(C("E0_factor", 0, 127, 0, 100, 0, 0, rel_at=(8, 0)))
    return cs


def heldout_cases():
    return [C("ho_a17_h23_r41_c10", 17, 23, 41, 77, 1, 0), C("ho_a99_h3_r7_c01", 99, 3, 7, 12, 0, 1),
            C("ho_a2_h126_r2", 2, 126, 2, 5, 1, 1), C("ho_a126_h0_r126", 126, 0, 126, 127, 1, 1),
            C("ho_a50_h127_r50", 50, 127, 50, 33, 0, 1, rel_at=(100, 31)),
            C("ho_a8_h9_r127", 8, 9, 127, 16, 1, 0, tail=40), C("ho_vol_3", 0, 2, 3, 3, 0, 0),
            C("ho_vol_11", 1, 1, 5, 11, 1, 1), C("ho_vol_17", 3, 0, 4, 17, 0, 1),
            C("ho_vol_57", 7, 60, 9, 57, 1, 0), C("ho_rel_in_hold", 11, 127, 22, 88, 0, 0, rel_at=(20, 1)),
            C("ho_rel_in_atk", 60, 90, 60, 101, 0, 1, rel_at=(13, 44))]


HELDOUT_SHA256 = "918bb154e25dd3b23a5d4cb661ea98dbe38a827fd23e30e31ff2041ae3774cf4"
QUICK = ["atk_c0_i64", "atk_c1_i64", "rel_c0_i64", "rel_c1_i64", "both_c1_a30_r30", "hold_i0", "hold_i40",
         "hold_lt_atk", "hold_inf_rel", "rel_inf_c", "rel_in_atk_c1", "vol_0", "vol_19", "vol_20", "vol_127", "E0_factor"]


def env_of(c):
    n = lambda i: i / 127.0
    return {"attack": n(c["a"]), "hold": n(c["h"]), "release": n(c["r"]), "volume": c["v"], "bRetriggerMode": 1,
            "start": 0, "acurve": c["ac"], "rcurve": c["rc"]}


def sched_of(c):
    s = {0: [(0, 15)]}
    if c["rel_at"]: s.setdefault(c["rel_at"][0], []).append((c["rel_at"][1], 0))
    return s


def nblocks(c):
    N = EV.attack_steps(c["a"]); Hc = EV.hold_count(c["h"]); R = EV.release_steps(c["r"])
    if c["rel_at"]: t = c["rel_at"][0] * 64 + c["rel_at"][1] + (0 if c["r"] == 127 else R)
    else: t = EV.CLOSE + max(N - 1, Hc - 1) + (0 if c["r"] == 127 else R)
    return int(math.ceil((t + 64) / 64.0)) + c["tail"]


# ------------------------------------------------------------------------------------------------ rig
class EnvRig:
    def __init__(self):
        H.LEN = LONG                                            # stand-in reader length (disclosed)
        self.p = p = H.PlayerRig(); e = self.e = p.e
        e.w32(p.pu + 0xf8, fake_obj(e, "CEDisp", {2: lambda em: em.setr(0, THREAD)}))
        self.direct = []
        e.add_watch(0x164460, lambda em: self.direct.append("atk"))
        e.add_watch(0x1645c0, lambda em: self.direct.append("rel"))
        self.amp = e.u32(p.pu + 0x100)

    def run(self, c, nblk):
        p, e = self.p, self.e; env = env_of(c)
        p.set_env({"attack": env["attack"], "release": env["release"], "volume": c["v"], "bRetriggerMode": 1, "start": 0})
        e.wr(p.amp + 0x30, struct.pack("<d", env["hold"]))       # AmpEnvelopeData hold norm
        self.direct.clear()
        e.call(0x1643ac, p.pu, c["ac"]); e.call(0x16450c, p.pu, c["rc"])
        if self.direct != ["atk", "rel"]: raise RuntimeError("curve setters did not take the direct path: %r" % self.direct)
        p.snapshot("case"); p.restore("case")
        sched = sched_of(c); raw = bytearray(); idx = None
        for b in range(nblk):
            for (o, t) in sched.get(b, []): p.dispatch(o, t)
            f, r = p.render(); raw += H.bits(f)
            if b == 0: idx = struct.unpack("<4i", e.rd(self.amp + 0x80, 16))     # +0x80 vol, +0x84 atk, +0x88 hold, +0x8c rel
        return bytes(raw), idx


ALTS = {"attack/release cube in f32": {"curve": "pow3_f32"}, "linear in dB (60 dB)": {"curve": "db"},
        "square law": {"curve": "square"}, "f32 ramp accumulation": {"acc": "f32"},
        "hold counted from hold start": {"hold_excl_attack": True}}


def vol_plant_c(i):                           # planted (c): segment 15..19 extended to 20
    if i == 20:
        lo, hi, base, c, s = EV.TABLES["vol"][2]
        return EV.f32(c + EV.f32(float(i - base) * s))
    return EV.volume(i)


PLANTS = {"a": "attack/release curve settings swapped (0 <-> 1)", "b": "hold one sample short (+0xec - 1)",
          "c": "volume segment boundary moved (index 20 uses the 15..19 segment)"}


def model(c, alt=None, plant=None):
    env = env_of(c)
    if plant == "a": env["acurve"], env["rcurve"] = 1 - c["ac"], 1 - c["rc"]
    a = dict(alt or {})
    if plant == "b": a["hold_delta"] = -1
    if plant == "c": a["vol_fn"] = vol_plant_c
    return EV.run(env, sched_of(c), nblocks(c), alt=a or None)


def first_diff(x, y):
    if x == y: return None
    return next((k for k in range(min(len(x), len(y)) // 8) if x[8 * k:8 * k + 8] != y[8 * k:8 * k + 8]), min(len(x), len(y)) // 8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true"); ap.add_argument("--plant", choices=sorted(PLANTS))
    ap.add_argument("--no-heldout", action="store_true"); ap.add_argument("--out")
    a = ap.parse_args()
    im = EV.load_tables()
    static(im)
    ho = heldout_cases()
    dg = hashlib.sha256(json.dumps(ho, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    check(dg == HELDOUT_SHA256, "held-out case list digest %s (pre-registered in the A-H009 HANDOFF)" % dg[:16])
    cs = main_cases() + ([] if a.no_heldout else ho)
    if a.quick: cs = [c for c in cs if c["name"] in QUICK]
    print("== E emulation: %d cases%s" % (len(cs), (" with PLANTED error (%s): %s" % (a.plant, PLANTS[a.plant])) if a.plant else ""))
    rig = EnvRig(); rows = []; altfail = {k: 0 for k in ALTS}; t0 = time.time()
    for c in cs:
        nb = nblocks(c); raw, idx = rig.run(c, nb)
        idx_ok = idx == (c["v"], c["a"], c["h"], c["r"])
        d = first_diff(raw, model(c, plant=a.plant))
        nz = sum(1 for k in range(len(raw) // 8) if raw[8 * k:8 * k + 8] != b"\0" * 8)
        silent_end = raw[-8 * 64:] == b"\0" * (8 * 64) or c["r"] == 127
        rows.append({"name": c["name"], "frames": len(raw) // 8, "nonzero": nz, "first_diff": d, "idx": idx,
                     "sha256": hashlib.sha256(raw).hexdigest()})
        check(d is None and idx_ok and silent_end, "%-20s %7d frames (%7d non-zero) %s%s" % (
            c["name"], len(raw) // 8, nz, "bit-exact" if d is None else "first diff at frame %d" % d,
            "" if idx_ok else " INDEX MISMATCH %r" % (idx,)))
        if not a.plant:
            for k, alt in ALTS.items():
                if first_diff(raw, model(c, alt=alt)) is not None: altfail[k] += 1
    print("  (%.0f s)" % (time.time() - t0))
    if not a.plant:
        print("== ALT alternative laws on the same emulator output (each must fail on >= 1 case)")
        for k, n in altfail.items(): check(n > 0, "ALT %-32s fails on %d / %d cases" % (k, n, len(cs)))
    if a.out: json.dump({"rows": rows, "alt": altfail, "plant": a.plant, "fails": FAILS}, open(a.out, "w"), indent=1)
    print("RESULT: %s (%d failures)" % ("PASS" if not FAILS else "FAIL", len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
