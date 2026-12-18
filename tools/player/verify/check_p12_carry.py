"""Predict the +12 unit take's carried read fraction (A-F014, A-F015) from the voice before it, in emulation.

On the unit (A-F013) track 1 played one pad hit each at pitch 0, +7 and +12 semitones, in that order, TIME STRETCH
OFF, loop off, on a 16,439-frame sample, each voice running to its natural end before the next hit. The +12 take was
then fitted with a start fraction of about 1/3 (A-F015). This script predicts that fraction instead of fitting it:
it plays the same sequence through the real 1.60 PlayerUnit, PPM and Scratch engine in emulation (the published rig
in tools/seq/verify, region start 0, length 16,439) and through tools/player/region_loop.Player, and reports the
fraction the +12 voice's first frame reads. Nothing here uses the recordings.

How the pitch is changed between voices: on an idle track a same-mode stretch-setter call drops its cents (A-F036),
so each change goes through mode 1 and back to mode 0 (0 -> 1 -> 0 carries the fraction, A-F038; the script checks
that the carried value is unchanged by it). On the unit the pitch was changed with the PITCH encoder, a path the rig
does not model; any path that leaves the fraction alone gives the same result.

Assumption: the voice starts 44 frames after a dispatch at offset 0 in its block (S-F050), as for every FULL in the
rig. The live pad hit's offset on the unit is not known; --sweep prints the prediction for every offset 0-63.

Inputs you supply: your own 1.60 EP085_Main_R (SP16_APP) and the rig's libraries (SP16_LIBDIR). Run from the
repository root:
  SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_p12_carry.py [--sweep]
"""
import argparse, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
sys.dont_write_bytecode = True

import numpy as np                                             # noqa: E402
import check_region_loop as CR                                 # noqa: E402  (sets up the rig's import path)
from emu import f2u                                            # noqa: E402
import scratch_engine as SE                                    # noqa: E402
import region_loop as RL                                       # noqa: E402

F = np.float32
SLEN = 16439                                                   # the unit's sample (A-F015): 16,439 frames
RENDER = 0xe0d10                                               # Scratch render: r0 = engine, r2 = frames
SEQ = ((0, 300), (700, 200), (1200, 4))                        # (cents, blocks after the hit): each voice ends


class Run:
    def __init__(self):
        self.xL, self.xR = CR.signal("noise")
        self.rig = CR.Rig(self.xL, self.xR); self.p = self.rig.p; self.e = self.rig.e
        self.calls = []
        def at_render(em):
            s = em.r(0)
            self.calls.append((em.r(2), struct.unpack("<f", em.rd(em.u32(s + 0x54), 4))[0]))
        self.e.add_watch(RENDER, at_render)

    def f50(self):                                             # Scratch +0x50, the carried read fraction
        e = self.e; scr = e.u32(e.u32(self.p.pu + 0xfc) + 8)
        return struct.unpack("<f", e.rd(scr + 0x50, 4))[0]

    def set_pitch(self, cents):
        a = self.f50()
        self.e.call(CR.SETTER, self.p.pu, 1, cents & 0xffffffff, f2u(1.0))
        self.e.call(CR.SETTER, self.p.pu, 0, cents & 0xffffffff, f2u(1.0))
        assert self.f50() == a, "the mode bounce changed the fraction"
        ratio = struct.unpack("<f", self.e.rd(self.p.pu + 0xc8, 4))[0]
        assert ratio == float(SE.pitch_ratio(self.C, 0, cents)[1]), "pitch not applied"

    def real(self, offset7=0, pre=()):
        p = self.p; p.restore("s")
        self.e.wr(p.pb + 0x24, struct.pack("<iiiB", 0, 0, SLEN, 0))
        for c in pre:                                          # earlier voices on the track, each to its end
            self.set_pitch(c); p.dispatch(0, 15)
            for _ in range(700): p.render()
        info = {}
        for cents, nb in SEQ:
            self.set_pitch(cents)
            for _ in range(20): p.render()                    # idle gap
            n0 = len(self.calls); p.dispatch(offset7 if cents == 700 else 0, 15)
            for _ in range(nb): p.render()
            info[cents] = (len(self.calls) - n0, sum(n for n, _ in self.calls[n0:]), self.f50())
        first12 = self.calls[n0][1]       # first frame's fraction = the carried one, since ratio 2 adds 0 to it
        return first12, info


def model():
    C = SE.load(os.environ["SP16_APP"])
    pl = RL.Player(C, 1.0, 44100)
    xs = (lambda j: 0.0, lambda j: 0.0)                       # the fraction does not depend on the signal
    for cents, nb in SEQ[:2]:
        pl.set_pitch(cents); pl.trigger(0, 0, SLEN, False)
        for _ in range(nb): pl.block(xs)
    return float(pl.e.f)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--sweep", action="store_true"); a = ap.parse_args()
    r = Run(); r.C = SE.load(os.environ["SP16_APP"])
    f12, info = r.real()
    for cents, (ncall, nfr, f) in info.items():
        print("voice %+5d cents: %3d engine calls, %5d frames, fraction after %.9f" % (cents, ncall, nfr, f))
    m = model()
    print("predicted start fraction of the +12 voice: emulated %.9f, region_loop model %.9f" % (f12, m))
    ok = F(f12).tobytes() == F(m).tobytes()
    for pre in ((333,), (-1200,), (700, 250)):                 # history before the pitch-0 voice must not matter
        g, _ = r.real(pre=pre); ok &= g == f12
        print("  with earlier voices at %s cents: %.9f" % (pre, g))
    if a.sweep:
        for o in range(64):
            print("  +7 hit dispatched at offset %2d: %.9f" % (o, r.real(offset7=o)[0]))
    print("PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
