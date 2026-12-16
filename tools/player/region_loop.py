"""Model of the 1.60 sample region: start, end (start + length), loop start and loop on/off, for a TIME STRETCH OFF
(mode 0, Scratch engine) voice played forward, from the voice parameters to the PlayerUnit output.

Own code (MIT, see LICENSE at the repository root), no firmware bytes. Builds on scratch_engine.py (the Scratch engine
and its constants, read at run time from your own 1.60 EP085_Main_R by scratch_engine.load) and on
tools/seq/voice_trigger.py (the Amplifier volume law).

Where 1.60 applies the region (A-H007, static + emulated):
  PPM voice parameters 0x15edec   PlaybackData +0x24 start, +0x28 loop start, +0x2c length, +0x30 loop on (frames;
                                  bytes for the flag). start' = max(start, 0) -> PU+0x158 (0x16556c);
                                  end = min(start + length, sample length PPM+0x74) -> PU+0x15c (0x1656a0), the raw
                                  (unclamped) start is used in the sum; loop start -> PU+0x164 (0x1658e0); loop flag
                                  -> PU+0x160 and PU+0x95 (0x1657d8). Param locks (PPM +0x34/+0x3c/+0x44) not modelled.
  voice start 0x166948            copies them to the voice fields +0x9c start, +0xa0 end, +0xac loop start, +0x95 loop.
  loop setup 0x166b04             (voice start and every block) loop off -> Scratch loop disabled, lo 0, hi 0x7fffffff;
                                  loop on -> ls = max(loop start, 0), e = max(end, 0); if e - ls < 128 the Scratch loop
                                  is disabled (the PlayerUnit loop flag stays on); else lo = ls (0xde564, which also
                                  sets hi = 0x7fffffff), hi = e if e > ls (0xde57c), enabled (0xde4d8).
  wrap in 0xde7bc                 per output frame, each integer step of the read position (I += 1) is followed by
                                  `if loop enabled and I >= hi: I = lo`; the fraction f carries. No crossfade: the
                                  declick flag Scratch+0x3c is cleared by the ctor and its only setter 0xe00b8 has no
                                  caller.
  block split 0x167350            when a wrap falls in a block (not the voice-start block 0x166dc4), the block is
                                  rendered as two Scratch calls split at the last wrap frame w (0xdfb44 position set in
                                  between; Scratch slot 4 0xde310 only forwards to reader slot 20). The render 0xe0d10
                                  reads position and rate at table index cursor+j but the fraction at index j (r6), so
                                  frames w.. interpolate with the fractions of frames 0.. (no effect at pitch 0).
  end, loop off                   0x1664a0 endJudgeAndZeroFiller: if the block's new position > end, the output frames
                                  after the LAST frame whose integer read position == end are zeroed (nothing is zeroed
                                  when no frame sits exactly on end, so frames past the end point are played); 0x167710
                                  then clears the sounding flag PU+0x94 when the new position >= end; later blocks are
                                  not rendered (silence) and render 0x167c00 resets PU+0x98 to the voice start.
Scope: mode 0, forward, PlayerUnit LFO offsets +0xe4/+0xe8/+0xec = 0, loop-sync offset PU+0x180 = 0 (0x165b20; not
modelled), one FULL at offset 0 on an idle track (voice onset 44 frames into the block, H011) or a retrigger after the
voice ended; Amplifier in HOLD (attack 0, release 0): output = f32(engine output x volume gain). Reverse with loop
(0xde7bc +0xd branch) is not modelled (A-H008).
"""
import numpy as np
import scratch_engine as SE

F = np.float32
ONE = SE.ONE
LOOP_MIN = 0x80                       # 0x166b04: loop disabled when end - loop start < 0x80
HI_NONE = 0x7fffffff                  # 0xde564 resets the loop end to INT_MAX
ONSET = 44                            # FULL on an idle track: the voice starts 44 frames after the step offset


def voice_params(start, loop_start, length, loop_on, sample_len):
    """0x15edec: PlaybackData -> PlayerUnit pending region fields (no param locks)."""
    s = max(start, 0)
    end = min(start + length, sample_len)
    return dict(start=s, end=end, loop_start=loop_start, loop=bool(loop_on))


def loop_config(p):
    """0x166b04 for a forward voice with no LFO offsets: (enabled, lo, hi) of the Scratch loop fields +0xc/+0x10/+0x14."""
    if not p["loop"]: return (False, 0, HI_NONE)
    ls = max(p["loop_start"], 0); e = max(p["end"], 0)
    if e - ls < LOOP_MIN: return (False, None, None)        # dfe24(0): lo/hi left as they were
    lo = ls; hi = e if e > ls else HI_NONE
    return (hi > lo, lo, hi)


class Engine(SE.Engine):
    """scratch_engine.Engine with the 0xde7bc loop wrap (forward)."""
    def render_loop(self, xs, I, n, loop, split=True, wrap_to_start=None, reset_frac_on_wrap=False,
                    end_inclusive=False, xfade=0, self_frac=False):
        """Returns (L, R, I_end, ipos list, wraps). loop = (enabled, lo, hi); split = this is a per-block call of
        0x167350 (False in the voice-start block). The other keyword arguments are the alternative explanations of
        A-H007 (all off = 1.60); self_frac = each frame interpolates with its own fraction."""
        c = self.c
        en, lo, hi = loop
        rates = self.rate_table(n)
        rev = self.cur < 0
        L, R, ipos, wraps = [], [], [], []
        fr = []
        for k in range(n):                        # 0xde7bc: integer position table +0x58, fraction table +0x54
            rs = rates[k]; r = F(abs(rs))
            f = F(self.f + r)
            if abs(float(rs) - 1.0) <= c.snap_eps and abs(float(f) - 1.0) > c.snap_eps:
                f = F(f - F(F(f - ONE) * c.snap_k)) if float(f) > c.snap_hi else ONE
            while f >= ONE:
                f = F(f - ONE)
                if rev: I -= 1; continue
                I += 1
                if en and (I > hi if end_inclusive else I >= hi):
                    I = wrap_to_start if wrap_to_start is not None else lo
                    wraps.append(k)
                    if reset_frac_on_wrap: f = F(0.0)
            self.f = f
            ipos.append(I); fr.append(f)
        # 0x167350 splits the block at the last wrap (two 0xe0d10 calls; not in the voice-start block 0x166dc4).
        # 0xe0d10 reads the position (and rate) at table index cursor+j but the FRACTION at index j (r6, e0e40 /
        # e100c): in the second call the fractions are those of the block's first frames.
        w = wraps[-1] if (split and wraps) else 0
        for k in range(n):
            rs = rates[k]; r = F(abs(rs)); I = ipos[k]
            f = fr[k - w] if (k >= w and not self_frac) else fr[k]
            if abs(F(self.coefr - r)) > c.eps_r: self.recompute(r)
            if not rev:
                if f < SE.HALF: t = F(float(f) * 2.0); s0 = 2 * I - 1
                else: t = F((float(f) - 0.5) * 2.0); s0 = 2 * I
            else:
                if f > SE.HALF: t = F((1.0 - float(f)) * 2.0); s0 = 2 * I - 1
                else: t = F((0.5 - float(f)) * 2.0); s0 = 2 * I
            g = self.G if I >= 0 else F(0)
            for ch in (0, 1):
                x = xs[ch]
                y = self._cubic(t, *(self._grid(x, s0 + i) for i in range(4)))
                v = self._section(self._section(self.z(y * g), ch, 0), ch, 1)
                if r < SE.HALF: v = self._section(v, ch, 2)
                (L if ch == 0 else R).append(v)
        if xfade and wraps:                       # alternative (d): a linear fade over `xfade` frames at each wrap
            for k in wraps:
                for j in range(xfade):
                    i = k + j
                    if i < n:
                        g = F((j + 1) / float(xfade + 1)); L[i] = F(L[i] * g); R[i] = F(R[i] * g)
        return L, R, ipos[-1] if n else I, ipos, wraps


class Player:
    """One track: PlayerUnit region / loop / end logic around the Scratch engine, output after the Amplifier (HOLD).
    alt: dict of alternative-explanation switches passed to Engine.render_loop, plus 'end_off_by' (planted error:
    the end point used by the end judge and the loop end is shifted by this many frames)."""
    def __init__(self, c, vol, sample_len, n_block=64, alt=None):
        self.c = c; self.vol = F(vol); self.len = sample_len; self.N = n_block
        self.e = Engine(c); self.alt = dict(alt or {})
        self.sounding = False; self.I = 0; self.p = None; self.onset = None; self.lcfg = (False, 0, HI_NONE)
        self.ratio = ONE

    def set_pitch(self, cents):
        """Stretch setter, mode 0, on an idle track (scratch_engine.Track.setter semantics for mode 0)."""
        _, self.ratio = SE.pitch_ratio(self.c, 0, cents)

    def trigger(self, start, loop_start, length, loop_on, onset=ONSET):
        p = voice_params(start, loop_start, length, loop_on, self.len)
        d = self.alt.get("end_off_by", 0)
        if d: p["end"] += d
        self.p = p; self.onset = onset

    def _cfg(self):
        en, lo, hi = loop_config(self.p)
        if lo is None: lo, hi = self.lcfg[1], self.lcfg[2]
        self.lcfg = (en, lo, hi)
        return self.lcfg

    def _engine(self, xs, n, split):
        a = self.alt
        L, R, self.I, ipos, wraps = self.e.render_loop(
            xs, self.I, n, self._cfg(), split=split, self_frac=a.get("self_frac", False),
            wrap_to_start=(self.p["start"] if a.get("wrap_to_start") else None),
            reset_frac_on_wrap=a.get("reset_frac"), end_inclusive=a.get("end_inclusive"), xfade=a.get("xfade", 0))
        if not self.p["loop"]:                                   # 0x1664a0 then 0x167710
            end = self.p["end"]
            if self.I > end:
                hit = [k for k in range(n) if ipos[k] == end]
                if hit:
                    for k in range(hit[-1] + 1, n): L[k] = F(0.0); R[k] = F(0.0)
            if self.I >= end: self.sounding = False
        return L, R

    def block(self, xs):
        """One 64-frame PlayerUnit block -> (L, R) float32 lists, after the Amplifier."""
        N = self.N
        L = [F(0.0)] * N; R = [F(0.0)] * N
        if self.onset is not None:                              # voice start inside this block (0x166dc4)
            o = self.onset; self.onset = None
            self.sounding = True; self.I = self.p["start"]
            self.e.set_rate(self.ratio)                           # rate push at voice start (0x166f1c, forward)
            l, r = self._engine(xs, N - o, False)
            L[o:] = l; R[o:] = r
        elif self.sounding:
            self.e.set_rate(self.ratio)                           # per-block push (0x167454)
            L, R = self._engine(xs, N, True)
        v = self.vol
        return [F(x * v) for x in L], [F(x * v) for x in R]
