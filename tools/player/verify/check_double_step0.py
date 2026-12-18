"""Check tools/player/double_step0.py (A-H020: two FULL triggers at (b, o) and (b+1, 0), the "double step 0") against the
real 1.60 routines.

S  static: instruction assertions recomputed from your app along latch 0x1565f8 -> render 0x167c00 (apply 0x15f5cc,
   close c9bc0 at +0x150, c9c10 -> PU+0x154 / +0x18c) -> voice render 0x166dc4 (old voice [0, ic), new voice at
   out + 8*ic from the region start) -> Amplifier stage 0x167924 (trigger c97dc at +0x18c) -> Amplifier render c9068
   (jump table: state 4 -> c90c4, which clears +0x115 and runs c8a68 with the stored step +0xc8, count +0xd0).
   CLOSE = 44 from the default Amplifier ctor 0xc84e8 (`mov r3, #0x2c`, called by the PlayerUnit ctor at 0x1630c0).
   Negative scans with positive controls: stores to Amplifier +0xc8 (close step) in 0xc8000..0xca800 are exactly the two
   ctors and six state-entry sites, none inside the state-4 case; PlayerUnit stores to +0x154 / +0x18c are exactly the
   known set (ctor/reset -1, c9c10 result, countdown by n, -1 after use, HALF offset at 0x164178/0x1641c4).
E  emulation (published rig tools/seq/verify H011 PlayerRig: real PlayerUnit ctor/prepareToPlay/render, real PPM ctor,
   latch 0x1565f8 and apply, real Amplifier and Scratch engine; reader stand-in serving float32 arrays; pitch through
   the stretch setter 0x165210 on the idle track): development grid = shapes kick / soft (200-frame fade-in) / noise
   (seed 20) x cents 0, -2400, +1200 x volume 100, 60 x o in 0,1,5,10,12,14,16,19,20,21,23,30,40,63, each the double
   trigger D, the normal wrap R2 (FULL at (b, o) only) and R1 (FULL at (b+1, 0) only); held-out set HELDOUT (other o,
   noise seed 777, cents -700 / +500 / -1300, volume 127 / 30, attack 0.2, region start 300), frozen before its first
   run.  Every frame (L and R, raw float32 bits) vs double_step0.run; plus the hypothesis numbers (copy onset
   (b, o+44) for o <= 19, main onset (b+1, 44), lead 64 - o) observed at the voice-start site 0x166dc4.
ALT alternative laws, each must fail: second close recomputes its step (A3), second close keeps the running count,
   close 43, close 45, copy start 12 frames early (the S-F063 lead at lateness 50).
--plant lead12 | close45 | step   (model with that error) must exit 1.

Stand-ins (disclosed): reader (Python arrays), PlaybackData / AmpEnvelopeData switchables, tempo provider, PU+0xf8 box
(zeroed; the stretch setter takes its direct path).  The Sequencer is not run: the two FULL steps are latched through the
real PPM slot 3 0x1565f8 as the Sequencer's dispatch would (S-F047).  Inputs: your own 1.60 EP085_Main_R (SP16_APP) and
SP16_LIBDIR.  Nothing is written unless --out FILE (JSON report) is given.

Run from the repository root:
  SP16_APP=... SP16_LIBDIR=... .venv/bin/python tools/player/verify/check_double_step0.py [--plant P] [--no-heldout] [--out F]
"""
import argparse, hashlib, json, os, re, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import numpy as np                                             # noqa: E402
import H011_voice_trigger as H                                 # noqa: E402  (installs darwin_ctr_fix)
from standins import pyfn                                      # noqa: E402
from emu import f2u                                            # noqa: E402
import sp16img                                                 # noqa: E402
import double_step0 as D                                       # noqa: E402

F = np.float32
N, B, NBLK = 64, 4, 9
LEN = H.LEN
SETTER, AMP_STAGE, NEW_VOICE = 0x165210, 0x167924, 0x166dc4
FAILS = []
OFFS = [0, 1, 5, 10, 12, 14, 16, 19, 20, 21, 23, 30, 40, 63]
CENTS = [0, -2400, 1200]
VOLS = [100, 60]
HO_OFFS = [2, 7, 17, 18, 25, 33, 50, 62]
HO_CENTS = [-700, 500, -1300]
HO_VOLS = [127, 30]
PLANTS = {"lead12": {"copy_shift": -12}, "close45": {"close_len": 45}, "step": {"step_recompute": True}}
ALTS = {"A3_step_recomputed": {"step_recompute": True}, "count_not_restarted": {"no_restart": True},
        "close43": {"close_len": 43}, "close45": {"close_len": 45}, "copy_12_early": {"copy_shift": -12}}


def check(ok, msg):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok: FAILS.append(msg)


# ------------------------------------------------------------------------------------------------ static
S_INS = {
    0x156604: "str r4, [r0, #0x2c8]", 0x15660c: "str r2, [r0, #0x2c4]", 0x156614: "str r1, [r0, #0x2c0]",
    0x156618: "strb r2, [r3, #0x149]",
    0x167c00: "ldrb r3, [r0, #0x149]", 0x167e70: "bl #0x15f5cc", 0x167e78: "strb r3, [r4, #0x149]",
    0x167cdc: "ldrbeq r3, [r4, #0x14c]", 0x167e0c: "strb r3, [r4, #0x14c]", 0x167e10: "ldr r1, [r4, #0x150]",
    0x167e14: "bl #0xc9bc0", 0x167e1c: "bl #0xc9c10", 0x167e28: "str r0, [r4, #0x154]", 0x167e2c: "str r0, [r4, #0x18c]",
    0x167d2c: "bl #0x167710", 0x167d48: "bl #0x167924",
    0x166dcc: "ldr r6, [r4, #0x154]", 0x166df8: "str r0, [r4, #0x154]", 0x166e0c: "ldrb r3, [r4, #0x94]",
    0x166e84: "ldr r5, [r4, #0x9c]", 0x166f14: "strb r3, [r4, #0x94]", 0x166f1c: "bl #0x167ff8",
    0x166f40: "bl #0xdfb44", 0x166f50: "rsb r7, r6, r7", 0x166f80: "add r6, r8, r6, lsl #3", 0x166f98: "bl #0xdf20c",
    0x167948: "ldr r7, [r4, #0x18c]", 0x167a58: "bl #0xc9068", 0x167ad0: "bl #0xc97dc", 0x167ae4: "add r1, r1, r7, lsl #3",
    0xc9bc0: "ldr r2, [r0, #0x130]", 0xc9bd0: "strb ip, [r0, #0x115]", 0xc9bd8: "str r1, [r0, #0x10c]",
    0xc9bdc: "str r2, [r0, #0xd0]", 0xc9c10: "ldr r3, [r0, #0x110]", 0xc9c14: "cmp r3, #4",
    0xc9c18: "ldreq r0, [r0, #0xd0]", 0xc9c34: "addne r0, r2, r3",
    0xc90a8: "ldrls pc, [pc, r3, lsl #2]", 0xc90d0: "strb r5, [r4, #0x115]", 0xc90dc: "bl #0xc8a68",
    0xc90ec: "strne r5, [r4, #0x110]",
    0xc8a70: "ldr ip, [r0, #0xd0]", 0xc8aa4: "vldr d19, [r0, #0xc8]", 0xc8aac: "sub ip, ip, #1",
    0xc8ad0: "vsub.f64 d16, d16, d19", 0xc8ae8: "bgt #0xc8a88", 0xc8b1c: "str ip, [r0, #0xd0]",
    0xc92a8: "str r3, [r4, #0x110]", 0xc92ac: "vmul.f64 d16, d17, d16", 0xc92b0: "vstr d16, [r4, #0xc8]",
    0xc860c: "mov r3, #0x2c", 0xc8610: "str r3, [r4, #0x130]", 0x1630c0: "bl #0xc84e8",
}
JT = {0xc90b0 + 4 * 4: 0xc90c4, 0xc90b0 + 4 * 1: 0xc91ac, 0xc90b0 + 4 * 2: 0xc9144, 0xc90b0 + 4 * 3: 0xc90f8}
STEP_WRITERS = {0xc844c, 0xc85a0, 0xc913c, 0xc9290, 0xc92b0, 0xc9594, 0xc967c, 0xc97cc}
START_WRITERS = {0x1630fc, 0x163248, 0x166660, 0x16667c, 0x166df8, 0x16719c, 0x16751c, 0x167618, 0x167e28,  # +0x154
                 0x16312c, 0x163298, 0x164178, 0x1641c4, 0x167ae0, 0x167b6c, 0x167bb0, 0x167bc8, 0x167e2c}  # +0x18c


def scan_stores(im, lo, hi, offs):
    pats = [re.compile(r"\[(r\d+|sb|sl|fp|ip), #0x%x\]" % o) for o in offs]
    return {i.address for i in im.disasm(lo, hi)
            if i.mnemonic.startswith(("str", "vstr")) and any(p.search(i.op_str) for p in pats)}


def static(im):
    print("== S static (%d instructions, %d jump-table words)" % (len(S_INS), len(JT)))
    bad = []
    for a, want in sorted(S_INS.items()):
        i = im.disasm(a, a + 4); got = ("%s %s" % (i[0].mnemonic, i[0].op_str)) if i else None
        if got != want: bad.append((hex(a), got, want))
    for a, v in JT.items():
        if im.u32(a) != v: bad.append((hex(a), hex(im.u32(a)), hex(v)))
    for b in bad: print("    mismatch", b)
    check(not bad, "S: latch -> close -> start frame -> Amplifier path assertions, %d mismatches" % len(bad))
    w = scan_stores(im, 0xc8000, 0xca800, [0xc8])
    in_case4 = [a for a in w if 0xc90c4 <= a < 0xc90f8]
    check(w == STEP_WRITERS and not in_case4 and 0xc913c in w,
          "S: stores to Amplifier +0xc8 (close step) = %s; none in the state-4 case c90c4..c90f8 (control c913c found)"
          % sorted(hex(x) for x in w))
    w2 = scan_stores(im, 0xc8000, 0xca800, [0x130])
    check(w2 == {0xc84c4, 0xc8610}, "S: stores to Amplifier +0x130 (CLOSE) only in the two ctors: %s" % sorted(hex(x) for x in w2))
    w3 = scan_stores(im, 0x162f10, 0x168200, [0x154, 0x18c])
    check(w3 == START_WRITERS and 0x167e28 in w3,
          "S: PlayerUnit stores to +0x154/+0x18c = the known set (%d sites, control 0x167e28 = c9c10 result)" % len(w3))
    return {"mismatches": bad}


# ------------------------------------------------------------------------------------------------ rig
class Rig:
    def __init__(self):
        self.p = H.PlayerRig(); e = self.e = self.p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(self.p.pu + 0xf8, box)
        self.xL = np.zeros(LEN, F); self.xR = np.zeros(LEN, F)
        vt = e.u32(self.p.reader)

        def rread(em):
            st = em.r(1); st = st - (1 << 32) if st & 0x80000000 else st
            n, dst = em.r(2), em.r(3)
            buf = np.zeros(2 * n, dtype=F); lo = max(st, 0); hi = min(st + n, LEN)
            if hi > lo:
                buf[2 * (lo - st):2 * (hi - st):2] = self.xL[lo:hi]; buf[2 * (lo - st) + 1:2 * (hi - st):2] = self.xR[lo:hi]
            em.wr(dst, buf.tobytes()); em.setr(0, 1)
        e.w32(vt + 4 * 9, pyfn(e, "A20CheckReader.9", rread))
        self.amp = e.u32(self.p.pu + 0x100)

    def set_case(self, env, cents, xL, xR):
        self.xL, self.xR = xL, xR
        self.p.set_env(env)
        self.e.call(SETTER, self.p.pu, 0, cents & 0xffffffff, f2u(1.0))
        self.p.snapshot("case")

    def run(self, sched):
        self.p.restore("case"); out = bytearray()
        for b in range(NBLK):
            for (o, t) in sched.get(b, []): self.p.dispatch(o, t)
            fr, _ = self.p.render()
            for a, c in fr: out += struct.pack("<ff", a, c)
        return bytes(out), list(self.p.vstarts)


def shapes(seed):
    j = np.arange(LEN, dtype=np.float64)
    ph = (50.0 * j + 100.0 * 300.0 * (1.0 - np.exp(-j / 300.0))) / 44100.0
    kick = (0.9 * np.exp(-j / 2500.0) * np.sin(2 * np.pi * ph), 0.7 * np.exp(-j / 1800.0) * np.sin(2 * np.pi * ph + 0.4))
    fade = np.where(j < 200, 0.5 - 0.5 * np.cos(np.pi * np.minimum(j, 200) / 200.0), 1.0)
    soft = (0.8 * fade * np.sin(2 * np.pi * 220.0 * j / 44100), 0.6 * fade * np.sin(2 * np.pi * 330.0 * j / 44100 + 1.0))
    rng = np.random.default_rng(seed)
    noise = (rng.uniform(-0.7, 0.7, LEN), rng.uniform(-0.7, 0.7, LEN))
    return {k: (v[0].astype(F), v[1].astype(F)) for k, v in (("kick", kick), ("soft", soft), ("noise", noise))}


def env_of(vol, attack=0.0, start=0):
    return {"attack": attack, "release": 0.0, "volume": vol, "bRetriggerMode": 1, "start": start}


def sched_set(o):
    return {"D": {0: [(0, 15)], B: [(o, 15)], B + 1: [(0, 15)]}, "R2": {0: [(0, 15)], B: [(o, 15)]},
            "R1": {0: [(0, 15)], B + 1: [(0, 15)]}}


def dev_cases():
    out = []
    for sn in ("kick", "soft", "noise"):
        for cents in CENTS:
            for vol in VOLS:
                out.append(dict(shape=sn, seed=20, cents=cents, vol=vol, attack=0.0, start=0, offs=OFFS))
    return out


def heldout_cases():
    out = []; sh = ("noise", "kick", "soft")
    for i, o in enumerate(HO_OFFS):
        for k in range(3):
            out.append(dict(shape=sh[(i + k) % 3], seed=777, cents=HO_CENTS[(i + k) % 3], vol=HO_VOLS[(i + k) % 2],
                            attack=0.2 if (i + k) % 2 else 0.0, start=300 if k == 2 else 0, offs=[o]))
    return out


def expected_vstarts(o):
    v = [(0, 44)]
    if o + 44 < N: v.append((B, o + 44))
    elif o + 44 == N: pass                          # o == 20: the start at (b+1, 0) is replaced by the second FULL
    v.append((B + 1, 44))
    return v


def run_cases(rig, C, cases, alt=None, tag="", verbose=True):
    """Every case: D, R2, R1 on the rig vs the model. Returns (n compared, n bit-exact, onset failures)."""
    ncmp = nok = 0; onset_bad = []; S = {}; first = []
    for cs in cases:
        if cs["seed"] not in S: S[cs["seed"]] = shapes(cs["seed"])
        xL, xR = S[cs["seed"]][cs["shape"]]
        env = env_of(cs["vol"], cs["attack"], cs["start"])
        rig.set_case(env, cs["cents"], xL, xR)
        r1_done = False
        for o in cs["offs"]:
            for kind, sd in sched_set(o).items():
                if kind == "R1" and r1_done: continue
                raw, vs = rig.run(sd)
                m = D.run(C, env, xL, xR, cs["cents"], sd, NBLK, alt)
                ncmp += 1
                if raw == m: nok += 1
                elif len(first) < 3:
                    a = np.frombuffer(raw, np.uint32); b = np.frombuffer(m, np.uint32); k = int(np.nonzero(a != b)[0][0])
                    first.append((cs["shape"], cs["cents"], cs["vol"], o, kind, "frame %d" % (k // 2)))
                if kind == "D" and alt is None and cs["attack"] == 0.0 and cs["start"] == 0:
                    if [tuple(x) for x in vs] != expected_vstarts(o): onset_bad.append((cs["shape"], cs["cents"], o, vs))
                if kind == "R1": r1_done = True
    if verbose:
        for f in first: print("    first mismatch", f)
    return ncmp, nok, onset_bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", choices=sorted(PLANTS)); ap.add_argument("--no-heldout", action="store_true")
    ap.add_argument("--no-alt", action="store_true"); ap.add_argument("--out")
    a = ap.parse_args()
    t0 = time.time()
    app = os.environ.get("SP16_APP")
    im = sp16img.Image(app) if app else sp16img.Image()
    print("app sha256 %s (asserted by sp16img and scratch_engine.load)" % hashlib.sha256(im.data).hexdigest())
    rep = {"static": static(im)}
    C = D.load(app)
    rig = Rig()
    close_len = rig.e.u32(rig.amp + 0x130)
    check(close_len == D.CLOSE, "rig: Amplifier +0x130 after prepareToPlay = %d (model CLOSE %d)" % (close_len, D.CLOSE))
    alt = PLANTS.get(a.plant)
    print("== E development grid%s" % (" (PLANT %s: %s)" % (a.plant, alt) if alt else ""))
    dc = dev_cases()
    print("  case list sha256 %s" % hashlib.sha256(json.dumps(dc, sort_keys=True).encode()).hexdigest()[:16])
    n, ok, ob = run_cases(rig, C, dc, alt)
    check(n == ok, "E: development grid, %d/%d runs (D, R2, R1) bit-exact on every L/R float32 word" % (ok, n))
    if alt is None:
        check(not ob, "E: voice starts at 0x166dc4 = (b, o+44) for o <= 19 and (b+1, 44) for all o (%d deviations)" % len(ob))
    rep["dev"] = dict(runs=n, exact=ok, onset_deviations=len(ob))
    if not a.no_heldout:
        hc = heldout_cases()
        print("== H held-out (frozen): %d cases, list sha256 %s" % (len(hc), hashlib.sha256(json.dumps(hc, sort_keys=True).encode()).hexdigest()[:16]))
        n, ok, _ = run_cases(rig, C, hc, alt)
        check(n == ok, "H: held-out, %d/%d runs bit-exact" % (ok, n))
        rep["heldout"] = dict(runs=n, exact=ok)
    if alt is None and not a.no_alt:
        print("== ALT alternative laws (development grid, D/R2/R1)")
        rep["alt"] = {}
        for name, al in ALTS.items():
            n, ok, _ = run_cases(rig, C, dc, al, verbose=False)
            rep["alt"][name] = dict(runs=n, exact=ok)
            check(ok < n, "ALT %s fails: %d/%d runs differ" % (name, n - ok, n))
    rep["fails"] = FAILS; rep["seconds"] = round(time.time() - t0, 1)
    if a.out:
        json.dump(rep, open(a.out, "w"), indent=1)
    print("%s (%d failures, %.0f s)" % ("PASS" if not FAILS else "FAIL", len(FAILS), time.time() - t0))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
