"""Check tools/player/region_loop.py (start, end, loop start, loop on/off; TIME STRETCH OFF, forward) against the real
1.60 PlayerUnit run in emulation.

The real side: the published rig in tools/seq/verify (H011_voice_trigger.PlayerRig: real PlayerUnit ctor 0x162f10,
prepareToPlay 0x166338, render 0x167c00, real PPM ctor 0x15bea0 / s3 latch 0x1565f8 / apply 0x15f5cc -> voice
parameters 0x15edec, real TimeStretchManager and Scratch engine). Start (+0x24), loop start (+0x28), length (+0x2c) and
the loop flag (+0x30) are written into the rig's stand-in PlaybackData object and reach the PlayerUnit through the real
PPM code. The reader stand-in's read slot (vt+0x24) serves this script's float32 test signals (zero outside the
sample). Compared: every PlayerUnit output frame, L and R, as raw float32 bits, over a fixed grid of regions (edge
cases: start 0, end = sample length, end beyond it, end = start, end < start, end a few frames after start, loop start
before start / after end / negative, loop shorter than 128 frames, loops of 128 and 127 frames, wraps in the
voice-start block, several wraps per block) at pitches 0, +700, -500 and extras, plus random cases drawn with seed
20261216. A retrigger after a loop-off voice has ended is included.

--alt NAME runs a deliberately wrong model (it must FAIL): wrap_to_start (wrap to the start point instead of the loop
start), frac_reset (read fraction reset at the wrap), end_inclusive (wrap one frame later), xfade (8-frame fade at the
wrap), own_fraction (no split-call fraction quirk). --plant runs the model with the end point off by one (must FAIL).

Inputs you supply: your own 1.60 EP085_Main_R (SP16_APP) and the target libraries the rig needs (SP16_LIBDIR). Output:
a report on stdout and, with --out, a JSON file. No firmware bytes are written.
Run from the repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_region_loop.py [--quick]
"""
import argparse, json, math, os, random, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
SEQV = os.path.join(os.path.dirname(PLAYER), "seq", "verify")
sys.path[:0] = [os.path.join(SEQV, "lib"), os.path.dirname(SEQV), SEQV, PLAYER]
sys.dont_write_bytecode = True

import numpy as np                                             # noqa: E402
import H011_voice_trigger as H                                 # noqa: E402
from emu import f2u                                            # noqa: E402
from standins import pyfn                                      # noqa: E402
import scratch_engine as SE                                    # noqa: E402
import region_loop as RL                                       # noqa: E402

F = np.float32
SETTER = 0x165210
LEN, N = H.LEN, H.N
ALTS = {"wrap_to_start": {"wrap_to_start": True}, "frac_reset": {"reset_frac": True},
        "end_inclusive": {"end_inclusive": True}, "xfade": {"xfade": 8}, "own_fraction": {"self_frac": True}}


def signal(kind):
    j = np.arange(LEN)
    if kind == "ramp": return j.astype(F), (-j / 65536.0).astype(F)
    if kind == "sine":
        return np.sin(2 * np.pi * 441.0 * j / 44100).astype(F), (np.cos(2 * np.pi * 997.0 * j / 44100) * 0.5).astype(F)
    rng = np.random.default_rng(7)
    return rng.uniform(-1, 1, LEN).astype(F), rng.uniform(-1, 1, LEN).astype(F)


class Rig:
    def __init__(self, xL, xR):
        self.p = H.PlayerRig(); e = self.e = self.p.e
        box = e.malloc(0x40); e.wr(box, b"\0" * 0x40); e.w32(self.p.pu + 0xf8, box)   # setter direct path
        self.xL, self.xR = xL, xR
        vt = e.u32(self.p.reader)
        def rread(em):
            st = em.r(1); st = st - (1 << 32) if st & 0x80000000 else st
            n, dst = em.r(2), em.r(3)
            buf = np.zeros(2 * n, dtype=F); lo = max(st, 0); hi = min(st + n, LEN)
            if hi > lo:
                buf[2 * (lo - st):2 * (hi - st):2] = xL[lo:hi]; buf[2 * (lo - st) + 1:2 * (hi - st):2] = xR[lo:hi]
            em.wr(dst, buf.tobytes()); em.setr(0, 1)
        e.w32(vt + 4 * 9, pyfn(e, "RegionReader.9.%x" % id(self), rread))
        self.p.set_env(dict(H.ENVS["E0"])); self.p.snapshot("s")

    def run(self, cs, ops=()):
        e = self.e; self.p.restore("s")
        e.wr(self.p.pb + 0x24, struct.pack("<iiiB", cs["S"], cs["LS"], cs["Lg"], 1 if cs["loop"] else 0))
        e.call(SETTER, self.p.pu, 0, cs["cents"] & 0xffffffff, f2u(1.0))
        self.p.dispatch(0, 15)
        out = [self.p.render()[1] for _ in range(cs["blocks"])]
        for op, nb in ops:
            if op == "trig": self.p.dispatch(0, 15)
            out += [self.p.render()[1] for _ in range(nb)]
        return out


def model_ops(C, vol, cs, xL, xR, ops, alt=None):
    m = RL.Player(C, vol, LEN, N, alt=alt); m.set_pitch(cs["cents"]); m.trigger(cs["S"], cs["LS"], cs["Lg"], cs["loop"])
    xs = tuple((lambda a: (lambda j: a[j] if 0 <= j < LEN else F(0.0)))(a) for a in (xL, xR))
    out = []
    plan = [("first", cs["blocks"])] + list(ops)
    for op, nb in plan:
        if op == "trig": m.trigger(cs["S"], cs["LS"], cs["Lg"], cs["loop"])
        for _ in range(nb):
            L, R = m.block(xs); out.append(struct.pack("<%df" % N, *L) + struct.pack("<%df" % N, *R))
    return out


def nblocks(S, LS, Lg, loop, cents):
    r = 2.0 ** (cents / 1200.0); end = min(S + Lg, LEN); s = max(S, 0); ls = max(LS, 0)
    if loop and end - ls >= 128: src = max(end - s, 0) + 3.3 * (end - ls)
    elif loop: src = 2500
    else: src = max(end - s, 0) + 64 * r * 4
    return min(int(math.ceil(src / (64.0 * r))) + 3, 400)


GRID = [(0, 0, 1000, True), (0, 0, 1000, False), (43000, 43000, 2000, False), (43000, 43200, 5000, True),
        (42900, 43000, 1200, False), (5000, 5000, 0, False), (5000, 5000, 0, True), (5000, 5000, -300, False),
        (5000, 4000, -300, True), (5000, 5000, 3, False), (5000, 5000, 3, True), (2000, 1000, 800, True),
        (2000, 3000, 800, True), (2000, 2672, 800, True), (2000, 2673, 800, True), (2000, -500, 800, True),
        (-300, 0, 1000, False), (10000, 10050, 200, True), (10000, 9000, 60, True), (20000, 20500, 1000, False)]
EXTRA = [(10000, 10050, 200, True, 2400), (10000, 9000, 60, True, 2400), (5000, 5000, 3, False, -1300),
         (42900, 43000, 1200, False, 1900), (0, 0, 1000, True, -2400)]
SIGS = ("ramp", "sine", "noise")


def cases(quick):
    out = []; k = 0
    pitches = (0, 700) if quick else (0, 700, -500)
    for S, LS, Lg, lp in GRID:
        for c in pitches:
            out.append(dict(S=S, LS=LS, Lg=Lg, loop=lp, cents=c, sig=SIGS[k % 3])); k += 1
    for S, LS, Lg, lp, c in (EXTRA[:2] if quick else EXTRA):
        out.append(dict(S=S, LS=LS, Lg=Lg, loop=lp, cents=c, sig=SIGS[k % 3])); k += 1
    rng = random.Random("20261216-loop")                       # held-out style random draws, seed 20261216
    for _ in range(3 if quick else 8):
        S = rng.randint(0, 43000); Lg = rng.randint(200, 3000); end = min(S + Lg, LEN)
        LS = rng.randint(max(S - 2000, 0), end - 128); c = rng.choice([0, rng.randint(-2400, 2400)])
        out.append(dict(S=S, LS=LS, Lg=Lg, loop=rng.random() < 0.8, cents=c, sig=SIGS[k % 3])); k += 1
    for cs in out: cs["blocks"] = nblocks(cs["S"], cs["LS"], cs["Lg"], cs["loop"], cs["cents"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true"); ap.add_argument("--plant", action="store_true")
    ap.add_argument("--alt", choices=sorted(ALTS)); ap.add_argument("--out")
    a = ap.parse_args()
    C = SE.load(os.environ["SP16_APP"])
    H.VT.load_tables(None); vol = H.VT.volume(100)
    alt = dict(ALTS[a.alt]) if a.alt else {}
    if a.plant: alt["end_off_by"] = 1
    rigs = {}; rows = []; tot = bad = 0; nexact = 0
    todo = [(cs, ()) for cs in cases(a.quick)]
    todo.append((dict(S=1000, LS=1500, Lg=1000, loop=False, cents=700, sig="noise", blocks=15), (("render", 2), ("trig", 15))))
    for cs, ops in todo:
        if cs["sig"] not in rigs: rigs[cs["sig"]] = Rig(*signal(cs["sig"]))
        rig = rigs[cs["sig"]]
        real = rig.run(cs, ops)
        mod = model_ops(C, vol, cs, rig.xL, rig.xR, ops, alt=alt or None)
        n = b = 0
        for rb, mb in zip(real, mod):
            for i in range(2 * N):
                n += 1; b += rb[4 * i:4 * i + 4] != mb[4 * i:4 * i + 4]
        tot += n; bad += b; nexact += b == 0
        rows.append(dict(case=cs, ops=list(ops), samples=n, mismatches=b))
    print("region: %d cases (%d bit-exact), %d samples, %d bit-exact%s" % (
        len(rows), nexact, tot, tot - bad, (" [model variant: %s]" % alt) if alt else ""))
    for r in rows:
        if r["mismatches"]: print("  mismatch: %s ops=%s %d/%d" % (r["case"], r["ops"], r["mismatches"], r["samples"]))
    ok = bad == 0
    print("PASS" if ok else "FAIL")
    if a.out: json.dump(dict(rows=rows, samples=tot, mismatches=bad, variant=alt), open(a.out, "w"), indent=1)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
