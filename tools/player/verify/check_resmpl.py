"""Check tools/player/scratch_persistent.py against the real 1.60 Scratch engine run in emulation.

Two checks, both on the real 1.60 PlayerUnit (ctor 0x162f10, prepareToPlay 0x166338, render 0x167c00), PPM and
time-stretch manager, using the published rig in tools/seq/verify (H011_voice_trigger.PlayerRig) through the wrappers
in verify/rig/. Output is captured at the end of the Scratch render 0xe0d10, both channels, before the Amplifier.
  carry   OFF (mode 0): a voice at one pitch, then a voice at another on the same track. The model is ONE persistent
          engine object across both voices (fraction, gain, last ratio and section states carried; only the integer
          read position reset at the trigger) with the ratio-1 snap (A-F015, A-F016, A-F018). Compared over every
          engine call of both voices. Failing alternatives that must NOT be exact: no ratio-1 snap; a fresh engine for
          the second voice.
  resmpl  RESMPL (mode 1): tempo / sample BPM settings, forward and reverse, including the clamp edges and BPM 0; the
          model runs at ratio = +-speed_mode1(tempo, bpm) per engine call (A-F020, A-F021). Failing alternatives that
          must NOT be exact: BPM / tempo inverted; the M.TMP clamp 0.5...2.0 used in RESMPL.
  pairs   RESMPL voice pairs on one track that switch direction, with the second voice at speed exactly 1 (tempo =
          sample BPM), so a fraction carried from the first voice meets the ratio-1 snap. The snap tests the SIGNED
          ratio (A-F035): a forward voice at +1 is snapped, a reverse voice at -1 is not. Failing alternative that must
          NOT be exact: the snap tested on |ratio|.
Stand-ins (from the rig, disclosed): reader (float32 frames, 44,100 long), PlaybackData and envelope switchables, the
tempo provider (a fixed value per block), zeroed task box, bump malloc, single thread, N = 64 frames per block.

Inputs you supply: your own 1.60 EP085_Main_R (SP16_APP) and the target libraries the rig needs (SP16_LIBDIR), as for
tools/seq/verify. No firmware bytes are written. Run from the repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_resmpl.py [--quick]
"""
import argparse, math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAYER = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(HERE, "rig"), PLAYER]
sys.dont_write_bytecode = True

import numpy as np                                             # noqa: E402
import h3_rig as HR                                            # noqa: E402  (imports the H011 rig; runs init 0x1229c)
import scratch_persistent as SP                                # noqa: E402

F = np.float32
LEN = 44100


def same(a, b): return F(a).tobytes() == F(b).tobytes()
def nexact(a, b): return sum(1 for x, y in zip(a, b) if same(x, y))


def set_source(fn):
    HR.H.VT.src_sample = lambda j, ch: float(fn(j, ch))
    return tuple((lambda j, ch=ch: F(fn(j, ch)) if 0 <= j < LEN else F(0)) for ch in (0, 1))


def signals(seed):
    r = random.Random(seed)
    nz = {ch: [F(r.uniform(-1, 1)) for _ in range(LEN)] for ch in (0, 1)}
    return {"impulse": lambda j, ch: F(1.0) if j in (300 + 7 * ch, 43000 - 11 * ch) else F(0.0),
            "sine": lambda j, ch: F(0.7 * math.sin(2 * math.pi * (997.0 if ch == 0 else 3517.0) * j / 44100.0)),
            "noise": lambda j, ch: nz[ch][j]}


def run_model(c, xs, seq, start, no_snap=False, fresh_second=False):
    """seq = list of (ratio, n, new_voice). Returns (L, R) for the whole sequence."""
    e = SP.Engine(c, no_snap=no_snap); L = []; R = []; voices = 0
    for r, n, new in seq:
        if new:
            voices += 1
            if fresh_second and voices > 1: e = SP.Engine(c, no_snap=no_snap)
            e.new_voice(start)
        a, b = e.render_call(xs, r, n); L += a; R += b
    return L, R


def run_pairs_model(c, xs, seq, abs_snap=False):
    """seq = list of (ratio, n, start or None); a start marks a new voice."""
    e = SP.Engine(c, abs_snap=abs_snap); L = []; R = []
    for r, n, start in seq:
        if start is not None: e.new_voice(start)
        a, b = e.render_call(xs, r, n); L += a; R += b
    return L, R


def check_pairs(rig, c, quick):
    # (first tempo, first reverse, second reverse); sample BPM 120, second voice at tempo 120 -> speed exactly 1
    pairs = [(150.0, 0, 1), (97.3, 0, 1), (150.0, 1, 0), (61.7, 1, 1), (150.0, 0, 0), (200.0, 1, 0)]
    if quick: pairs = pairs[:3]
    xs = set_source(signals(5)["noise"])
    tot = ex = alt = 0; rows = []
    for tp, rev1, rev2 in pairs:
        rig.fresh(); rig.tempo(tp, 120.0); rig.reverse(rev1)
        pc, _ = rig.voice_mode(1, 0, 20)
        rig.tempo(120.0, 120.0); rig.reverse(rev2)
        nc, _ = rig.voice_mode(1, 0, 20)
        v1 = SP.speed_mode1(tp, 120.0); r1 = F(-v1) if rev1 else v1
        r2 = F(-1.0) if rev2 else F(1.0)
        # nc[0] closes the first voice in the trigger block, at the old speed; the second voice starts at nc[1]
        seq = [(r1, d["n"], (LEN if rev1 else 0) if i == 0 else None) for i, d in enumerate(pc)] + [(r1, nc[0]["n"], None)] + \
              [(r2, d["n"], (LEN if rev2 else 0) if i == 0 else None) for i, d in enumerate(nc[1:])]
        calls = pc + nc
        k, n = score(calls, run_pairs_model(c, xs, seq)); tot += n; ex += k
        alt += score(calls, run_pairs_model(c, xs, seq, abs_snap=True))[0]
        rows.append((tp, rev1, rev2, k, n))
    return dict(rows=rows, frames=tot, bit_exact=ex, alt_abs_snap=alt)


def score(calls, LR):
    gl = sum((d["L"] for d in calls), []); gr = sum((d["R"] for d in calls), [])
    return nexact(gl, LR[0]) + nexact(gr, LR[1]), 2 * len(gl)


def check_carry(rig, c, quick):
    pairs = [(p, q) for p in (700, 333, -700, 1234) for q in (1200, 700, 0, -1200)]
    if quick: pairs = [(700, 0), (700, 1200), (-700, -1200), (333, 700)]
    xs = set_source(signals(5)["noise"])
    tot = ex = nosnap = fresh2 = 0; rows = []
    for prev, nxt in pairs:
        rig.fresh()
        pc, _ = rig.voice(prev, 37); nc, _ = rig.voice(nxt, 20)
        rp, rn = SP.ratio_mode0(c, prev), SP.ratio_mode0(c, nxt)
        # nc[0] closes the previous voice in the trigger block; the new voice starts at nc[1]
        seq = [(rp, d["n"], i == 0) for i, d in enumerate(pc)] + [(rp, nc[0]["n"], False)] + \
              [(rn, d["n"], i == 0) for i, d in enumerate(nc[1:])]
        calls = pc + nc
        k, n = score(calls, run_model(c, xs, seq, 0)); tot += n; ex += k
        nosnap += score(calls, run_model(c, xs, seq, 0, no_snap=True))[0]
        fresh2 += score(calls, run_model(c, xs, seq, 0, fresh_second=True))[0]
        rows.append((prev, nxt, k, n))
    return dict(rows=rows, frames=tot, bit_exact=ex, alt_no_snap=nosnap, alt_fresh_second_voice=fresh2)


def check_resmpl(rig, c, quick):
    settings = [(150.0, 120.0, 0), (120.0, 120.0, 0), (12.0, 120.0, 0), (30.0, 120.0, 0), (600.0, 120.0, 0),
                (481.0, 120.0, 0), (150.0, 120.0, 1), (97.3, 133.1, 1), (2000.0, 100.0, 1), (91.7, 0.0, 0)]
    rr = random.Random(5150)
    settings += [(round(rr.uniform(20, 400), 3), round(rr.uniform(40, 240), 3), rr.randint(0, 1)) for _ in range(4)]
    sig = signals(424242)
    if quick: sig = {"noise": sig["noise"]}; settings = settings[:6] + settings[6:9]
    tot = ex = inv = m2 = 0; fails = []
    for sname, fn in sig.items():
        xs = set_source(fn)
        for tp, bpm, rev in settings:
            rig.fresh(); rig.tempo(tp, bpm); rig.reverse(rev)
            calls, _ = rig.voice_mode(1, 0, 30)
            start = LEN if rev else 0
            def seq(**kw):
                v = SP.speed_mode1(tp, bpm, **kw)
                return [(F(-v) if rev else v, d["n"], i == 0) for i, d in enumerate(calls)]
            k, n = score(calls, run_model(c, xs, seq(), start)); tot += n; ex += k
            if k != n: fails.append((sname, tp, bpm, rev, n - k))
            inv += score(calls, run_model(c, xs, seq(inverted=True), start))[0]
            m2 += score(calls, run_model(c, xs, seq(lo=F(0.5), hi=F(2.0)), start))[0]
    return dict(signals=len(sig), settings=len(settings), frames=tot, bit_exact=ex, fails=fails[:8],
                alt_inverted=inv, alt_mode2_clamp=m2)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true", help="fewer cases")
    ap.add_argument("--only", choices=("carry", "resmpl", "pairs"))
    a = ap.parse_args()
    c = SP.load(os.environ["SP16_APP"])
    rig = HR.Rig(); ok = True
    if a.only in (None, "carry"):
        r = check_carry(rig, c, a.quick)
        for prev, nxt, k, n in r["rows"]:
            print("carry : %5d -> %5d cents  %d/%d bit-exact" % (prev, nxt, k, n))
        print("carry : %d pairs, %d of %d engine samples (L+R) bit-exact; alternatives: no snap %d, fresh second voice %d"
              % (len(r["rows"]), r["bit_exact"], r["frames"], r["alt_no_snap"], r["alt_fresh_second_voice"]))
        ok &= r["bit_exact"] == r["frames"] and r["alt_no_snap"] < r["frames"] and r["alt_fresh_second_voice"] < r["frames"]
    if a.only in (None, "resmpl"):
        r = check_resmpl(rig, c, a.quick)
        print("resmpl: %d signals x %d tempo/BPM/reverse settings, %d of %d engine samples (L+R) bit-exact %s"
              % (r["signals"], r["settings"], r["bit_exact"], r["frames"], r["fails"] or ""))
        print("resmpl: alternatives: BPM/tempo inverted %d, M.TMP clamp %d (must be below %d)"
              % (r["alt_inverted"], r["alt_mode2_clamp"], r["frames"]))
        ok &= r["bit_exact"] == r["frames"] and r["alt_inverted"] < r["frames"] and r["alt_mode2_clamp"] < r["frames"]
    if a.only in (None, "pairs"):
        r = check_pairs(rig, c, a.quick)
        for tp, r1, r2, k, n in r["rows"]:
            print("pairs : speed %-9s %s -> 1.0 %s  %d/%d bit-exact" % (
                "%.6g" % SP.speed_mode1(tp, 120.0), "rev" if r1 else "fwd", "rev" if r2 else "fwd", k, n))
        print("pairs : %d pairs, %d of %d engine samples (L+R) bit-exact; alternative: snap on |ratio| %d"
              % (len(r["rows"]), r["bit_exact"], r["frames"], r["alt_abs_snap"]))
        ok &= r["bit_exact"] == r["frames"] and r["alt_abs_snap"] < r["frames"]
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
