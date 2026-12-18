# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Two FULL triggers on one sample track in consecutive blocks (the Sequencer's "double step 0" at a pattern-switch wrap,
S-F047 / S-F051) through the 1.60 PlayerUnit, mode 0, at any pitch (A-H020).

Law (1.60 EP085_Main_R, static source; docs/sample-player/README.md):
  * latch: PPM slot 3 0x1565f8 stores offset PPM+0x2c0, type +0x2c4 and sets PU+0x149; the render 0x167c00 applies it
    (0x15f5cc) and, for a FULL (+0x14c), calls the Amplifier close c9bc0(offset +0x150) -- +0x115 = 1, +0x10c = offset,
    count +0xd0 = CLOSE (+0x130 = 44, default Amplifier ctor 0xc84e8, `mov r3, #0x2c` @0xc860c) -- and c9c10, whose
    result is the new voice's start frame PU+0x154 and the Amplifier trigger frame PU+0x18c (0x167e28 / 0x167e2c):
    offset + 44, or the count +0xd0 (= 44 from frame 0) when the Amplifier is already closing (+0x110 == 4).
  * the close step +0xc8 = gain x f32(1/44) is written only on entry into state 4 (c913c, c9290, c92b0, c9594, c967c,
    c97cc); state 4 (c90c4) clears +0x115 and runs c8a68 with the stale step. A second close during a close therefore
    restarts the count (+0xd0 = 44) but not the step: the old voice's gain runs on, below zero.
  * voice render 0x166dc4 (+0x154 < n): old voice [0, ic) from its position, new voice [ic, n) from the region start
    (engine call split, rate pushed at the start, Scratch state carried); Amplifier stage 0x167924: render to +0x18c,
    trigger (c97dc), render on.
So, with FULLs at (b, o) and (b+1, 0) on a sounding track: o <= 19 -> a first voice at (b, o + 44) for 20 - o frames,
closed over 44 frames from (b+1, 0); o == 20 -> no first voice; o >= 21 -> the first close is re-counted from (b+1, 0)
with the old step (gain ends at g0 (o - 64) / 44); in every case the main voice starts at (b+1, 44).

The model is tools/player/scene_xfade.Track (latch / Amplifier / 0x167924 mixer, A-H017) with the pass-through voice
replaced by the persistent Scratch engine of tools/player/scratch_engine.py (A-H016), so it holds at any mode-0 pitch
and for unquantised samples.  Constants are read from your own 1.60 app at run time (load()).
alt (alternative laws / planted errors, None = 1.60): close_len (43 / 45), step_recompute (second close recomputes the
step from the current gain), no_restart (second close keeps the running count), copy_shift (the start frame of a FULL
that is not closing is moved by this many frames, e.g. -12).
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import numpy as np                                  # noqa: E402
import scene_xfade as SX                            # noqa: E402
import scratch_engine as SE                         # noqa: E402

CH = SX.CH
EV = SX.EV
VT = SX.VT
f32 = VT.f32
CLOSE = VT.CLOSE
F = np.float32


def load(app_path=None):
    """Envelope tables (envelope.load_tables) and Scratch constants (scratch_engine.load) from the 1.60 app."""
    app_path = app_path or os.environ.get("SP16_APP")
    EV.load_tables(app_path)
    return SE.load(app_path)


class Amp(SX.Amp):
    def close_at(self, o):                          # c9bc0, then c9c10
        a = self.alt
        if self.st == self.CLOSING:
            if a.get("no_restart"):
                self.start = False; self.close = True; self.relpend = False; self.cnt = o
                return self.closecnt
            if a.get("step_recompute"):
                ret = super().close_at(o)
                L = a.get("close_len", CLOSE)
                inv = VT.INV_CLOSE if L == CLOSE else f32(1.0 / L)
                self.dstep = float(f32(self.g)) * inv
                return ret
            return super().close_at(o)
        return super().close_at(o) + a.get("copy_shift", 0)


class Track(SX.Track):
    """One sample track, mode 0, at `cents`; sample = (xL, xR) float32 arrays (zero outside)."""

    def __init__(self, c, env, xL, xR, cents=0, alt=None):
        L = len(xL)
        self.xs = tuple((lambda a: (lambda j: a[j] if 0 <= j < L else F(0.0)))(a) for a in (xL, xR))
        super().__init__({0: (env, None)}, alt)
        self.amp = Amp(alt)
        self.amp.set_curve("attack", env.get("acurve", 0))
        self.amp.set_curve("release", env.get("rcurve", 0))
        self.T = SE.Track(c)
        self.T.setter(0, cents)                     # 0x165210 on the idle track: mode 3 -> 0, ratio, push

    def _voice_block(self):
        """0x167710 without scenes: 0x166dc4 (new voice inside the block) or 0x167350 (whole block)."""
        n = self.n; T = self.T; v = []
        assert self.sc_v == -1, "scene changes are outside this model"
        ic = self.iclose
        if ic != -1 and ic < n:                                  # 0x166dc4
            self.iclose = -1
            if ic > 0:
                if self.playing:                                 # old voice [0, ic): 0xdf898 / 0xdf20c
                    L, R = T.render(self.xs, ic); v += [(float(a), float(b)) for a, b in zip(L, R)]
                else:
                    v += [(0.0, 0.0)] * ic                        # zero-prefilled buffer (0x167c38..)
            T.new_voice(self.trig_start)                          # 0x166948.., push 0x166f1c, 0xdfb44(start)
            self.playing = True
            L, R = T.render(self.xs, n - ic); v += [(float(a), float(b)) for a, b in zip(L, R)]
            return v
        if self.playing:                                          # 0x167350
            T.block()
            L, R = T.render(self.xs, n); v = [(float(a), float(b)) for a, b in zip(L, R)]
        else:
            v = [(0.0, 0.0)] * n
        self._tail_counts()
        return v


def run(c, env, xL, xR, cents, sched, nblk, alt=None):
    """sched {block: [(offset, type)]} in dispatch order before that block's render (types 15 / 12 here).
    Returns interleaved float32 bytes (L, R per frame)."""
    p = Track(c, env, xL, xR, cents, alt); out = bytearray()
    for b in range(nblk):
        for ev in sched.get(b, []): p.dispatch(*ev)
        for fr in p.render(): out += struct.pack("<ff", *fr)
    return bytes(out)


def expected_onsets(b, o, n=64):
    """Hypothesis A-H020 as numbers (absolute frames): (copy start or None, copy full-gain frames, main voice start,
    first frame the double trigger can differ from a single FULL at (b+1, 0))."""
    first = b * n + o
    main = (b + 1) * n + CLOSE
    if o + CLOSE < n:
        return b * n + o + CLOSE, n - o - CLOSE, main, first
    return None, 0, main, first
