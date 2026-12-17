"""Check tools/player/region_loop.py (start, end, loop start, loop on/off, reverse; TIME STRETCH OFF) against the real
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
Reverse (PlaybackData +0x31 = 1, through the real PPM code to PU+0x96): a grid of regions (start 0, start < 0, end
beyond the sample, reverse loop end PU+0x168 clamped to the sample length and to 0x80, loop start before start / at or
after end / negative, loops of 127/128/150 frames, a wrap in the voice-start block, a voice going below frame 0 with
loop off and with the loop disabled) at pitches 0, +700, -500 and extras, random draws (seed 20261217, stream
"20261217-check"), retriggers reverse -> forward -> reverse, and mid-voice reverse toggles (PU+0x96 written by calling
the 1.60 setter 0x165a2c between blocks, standing in for the event path 0x159b4c -> 0x165954).

--alt NAME runs a deliberately wrong model (it must FAIL): wrap_to_start (wrap to the start point instead of the loop
start), frac_reset (read fraction reset at the wrap), end_inclusive (wrap one frame later), xfade (8-frame fade at the
wrap), own_fraction (no split-call fraction quirk), rev_first_end_minus1 (reverse voice starts at end - 1),
rev_wrap_hi (reverse wrap to PU+0x168 instead of PU+0x168 - 1), rev_fwd_region (reverse loops over [loop start, end)),
mirror (reverse = forward read of the time-reversed sample), no_neg_wrap (no PU+0x98 rewrite below frame 0).
--plant runs the model with the end point off by one; --plant-rev with the reverse wrap bound off by one (wrap when
I <= loop low instead of I < loop low). Both must FAIL. --reverse-only / --forward-only select the case groups.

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
REV_SET = 0x165a2c
ALTS = {"wrap_to_start": {"wrap_to_start": True}, "frac_reset": {"reset_frac": True},
        "end_inclusive": {"end_inclusive": True}, "xfade": {"xfade": 8}, "own_fraction": {"self_frac": True},
        "rev_first_end_minus1": {"rev_first_off": -1}, "rev_wrap_hi": {"rev_wrap_hi": True},
        "rev_fwd_region": {"rev_fwd_region": True}, "mirror": {"mirror": LEN - 1}, "no_neg_wrap": {"no_neg_wrap": True}}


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

    def region(self, cs, rev):
        self.e.wr(self.p.pb + 0x24, struct.pack("<iiiBB", cs["S"], cs["LS"], cs["Lg"], 1 if cs["loop"] else 0,
                                                1 if rev else 0))

    def run(self, cs, ops=()):
        """ops: ("render", n) | ("trig", n[, rev]) | ("rev", n, flag): 0x165a2c(PU, flag), then n blocks."""
        e = self.e; self.p.restore("s")
        self.region(cs, cs.get("rev", False))
        e.call(SETTER, self.p.pu, 0, cs["cents"] & 0xffffffff, f2u(1.0))
        self.p.dispatch(0, 15)
        out = [self.p.render()[1] for _ in range(cs["blocks"])]
        for op in ops:
            if op[0] == "trig":
                if len(op) > 2: self.region(cs, op[2])
                self.p.dispatch(0, 15)
            elif op[0] == "rev": e.call(REV_SET, self.p.pu, 1 if op[2] else 0)
            out += [self.p.render()[1] for _ in range(op[1])]
        return out


def model_ops(C, vol, cs, xL, xR, ops, alt=None):
    m = RL.Player(C, vol, LEN, N, alt=alt); m.set_pitch(cs["cents"])
    m.trigger(cs["S"], cs["LS"], cs["Lg"], cs["loop"], rev=cs.get("rev", False))
    xs = tuple((lambda a: (lambda j: a[j] if 0 <= j < LEN else F(0.0)))(a) for a in (xL, xR))
    out = []
    plan = [("first", cs["blocks"])] + list(ops)
    for op in plan:
        nb = op[1]
        if op[0] == "trig":
            m.trigger(cs["S"], cs["LS"], cs["Lg"], cs["loop"], rev=op[2] if len(op) > 2 else cs.get("rev", False))
        elif op[0] == "rev": m.set_reverse(op[2])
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
REV_GRID = [(0, 0, 1000, True), (0, 0, 1000, False), (43000, 43000, 2000, False), (43000, 43200, 5000, True),
            (42900, 42000, 1200, True), (5000, 5000, 0, True), (5000, 4000, -300, True), (5000, 5000, 3, False),
            (2000, 1000, 800, True), (2000, 3000, 800, True), (2000, 2672, 800, True), (2000, 2673, 800, True),
            (2000, -500, 800, True), (-300, 0, 1000, False), (-300, 100, 1000, True), (0, 950, 1000, True),
            (10000, 10050, 200, True), (10000, 9000, 10, True), (20000, 20500, 1000, False), (500, 2000, 300, True)]
REV_EXTRA = [(10000, 10050, 200, True, 2400), (10000, 9000, 10, True, 2400), (0, 0, 1000, False, 2400),
             (2000, 2500, 800, True, -1300), (0, 950, 1000, True, -2400), (100, 50, 30, True, 2400)]


def rev_nblocks(S, LS, Lg, loop, cents):
    """Reverse: to the start, then >= 3 cycles of the reverse loop [max(start, 0), PU+0x168)."""
    r = 2.0 ** (cents / 1200.0); end = min(S + Lg, LEN); s = max(S, 0)
    h = max(min(S + (end - LS), LEN), 128)
    if loop and h - s >= 128: src = max(end - s, 0) + 3.3 * (h - s)
    elif loop: src = 2500
    else: src = max(end - s, 0) + 64 * r * 4
    return min(int(math.ceil(src / (64.0 * r))) + 3, 400)


def rev_cases(quick):
    out = []; k = 0
    pitches = (0, 700) if quick else (0, 700, -500)
    for S, LS, Lg, lp in (REV_GRID[::2] if quick else REV_GRID):
        for c in pitches:
            out.append(dict(S=S, LS=LS, Lg=Lg, loop=lp, cents=c, rev=True, sig=SIGS[k % 3])); k += 1
    for S, LS, Lg, lp, c in (REV_EXTRA[:3] if quick else REV_EXTRA):
        out.append(dict(S=S, LS=LS, Lg=Lg, loop=lp, cents=c, rev=True, sig=SIGS[k % 3])); k += 1
    rng = random.Random("20261217-check")                     # random reverse draws, seed 20261217
    for _ in range(3 if quick else 8):
        S = rng.choice([rng.randint(-200, 43900), rng.randint(0, 3000)])
        Lg = rng.choice([rng.randint(-500, 3000), rng.randint(0, 300), rng.randint(128, 1500)])
        LS = rng.choice([S + rng.randint(-1500, 1500), rng.randint(-100, 44100), S + rng.randint(0, max(Lg - 128, 0))])
        c = rng.choice([0, rng.randint(-2400, 2400), rng.randint(-2400, 2400)])
        out.append(dict(S=S, LS=LS, Lg=Lg, loop=rng.random() < 0.7, cents=c, rev=True, sig=SIGS[k % 3])); k += 1
    for cs in out: cs["blocks"] = rev_nblocks(cs["S"], cs["LS"], cs["Lg"], cs["loop"], cs["cents"])
    return out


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
    ap.add_argument("--plant-rev", action="store_true", dest="plant_rev")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--reverse-only", action="store_true"); g.add_argument("--forward-only", action="store_true")
    a = ap.parse_args()
    C = SE.load(os.environ["SP16_APP"])
    H.VT.load_tables(None); vol = H.VT.volume(100)
    alt = dict(ALTS[a.alt]) if a.alt else {}
    if a.plant: alt["end_off_by"] = 1
    if a.plant_rev: alt["rev_bound_le"] = True
    rigs = {}; rows = []; tot = bad = 0; nexact = 0
    todo = []
    if not a.reverse_only:
        todo += [(cs, ()) for cs in cases(a.quick)]
        todo.append((dict(S=1000, LS=1500, Lg=1000, loop=False, cents=700, sig="noise", blocks=15), (("render", 2), ("trig", 15))))
    if not a.forward_only:
        todo += [(cs, ()) for cs in rev_cases(a.quick)]
        # retriggers after the voice ended: reverse -> forward -> reverse; mid-voice reverse toggles (0x165a2c)
        todo.append((dict(S=5000, LS=5000, Lg=300, loop=False, cents=300, rev=True, sig="noise", blocks=6),
                     (("trig", 6, False), ("render", 1), ("trig", 6, True))))
        todo.append((dict(S=3000, LS=3500, Lg=1000, loop=True, cents=700, rev=False, sig="noise", blocks=8),
                     (("rev", 30, True),)))
        todo.append((dict(S=3000, LS=3500, Lg=1000, loop=True, cents=-500, rev=True, sig="sine", blocks=10),
                     (("rev", 10, False), ("rev", 30, True))))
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
