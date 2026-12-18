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
Reverse (A-H008, PlaybackData +0x31 -> 0x165a2c writes PU+0x16c pending and PU+0x96 live; voice start 0x166948 copies
+0x16c -> +0x96 and +0x168 -> +0xb0):
  reverse loop end 0x15edec       PU+0x168 = max(min(raw start + (end - loop start), sample length), 0x80) (0x15ef18-
                                  0x15ef40 -> 0x1658e0): the forward loop length end - loop start, measured up from start.
  voice start 0x166dc4            I = end PU+0xa0 (0x166f18 ldrne r5, [r4, #0xa0]; the loop-sync offset is dropped);
                                  the rate push 0x166f1c negates the ratio (0x167ff8 eor sign bit).
  loop setup 0x166b04 (rev)       s = max(start, 0), h = max(+0xb0, 0); h - s < 128 -> loop disabled; else lo = s
                                  (0xde564), hi = h (0xde57c), enabled (0xde4d8 sets +0xc and +0xd).
  wrap in 0xde7bc (0xdea4c)       each integer step I -= 1 is followed by `if +0xd and I < lo: I = hi - 1`; fraction
                                  carried; wrap index/position reported as forward (block split 0x167350 identical).
  end, loop off                   0x1664a0 (0x166518): if the new position < start, zero the frames after the LAST
                                  frame whose position == start (none when no frame sits on start); 0x1678ac clears
                                  PU+0x94 when the new position <= start. Frames read below 0 have gain 0 (A-F037).
  below frame 0                   after each block 0x1677cc stores the new position in PU+0x98, the position the next
                                  block starts from; if it is < 0, 0x167890 stores newpos + end (if -newpos < end, else
                                  0). A reverse voice that keeps sounding below 0 (loop on but disabled) re-enters at
                                  the region end, once per crossing, at block granularity.
Scope: mode 0, PlayerUnit LFO offsets +0xe4/+0xe8/+0xec = 0, loop-sync offset PU+0x180 = 0 (0x165b20; not
modelled), one FULL at offset 0 on an idle track (voice onset 44 frames into the block, H011) or a retrigger after the
voice ended; a mid-voice reverse toggle via Player.set_reverse (0x165a2c, observed in one A-H008 run); Amplifier
in HOLD (attack 0, release 0): output = f32(engine output x volume gain).
"""
import numpy as np
import scratch_engine as SE

F = np.float32
ONE = SE.ONE
LOOP_MIN = 0x80                       # 0x166b04: loop disabled when end - loop start < 0x80
HI_NONE = 0x7fffffff                  # 0xde564 resets the loop end to INT_MAX
ONSET = 44                            # FULL on an idle track: the voice starts 44 frames after the step offset


def voice_params(start, loop_start, length, loop_on, sample_len, rev=False):
    """0x15edec: PlaybackData -> PlayerUnit pending region fields (no param locks). rev_hi = PU+0x168."""
    s = max(start, 0)
    end = min(start + length, sample_len)
    rev_hi = max(min(start + (end - loop_start), sample_len), LOOP_MIN)
    return dict(start=s, end=end, loop_start=loop_start, loop=bool(loop_on), rev=bool(rev), rev_hi=rev_hi)


def loop_config(p):
    """0x166b04 with no LFO offsets: (enabled, lo, hi) of the Scratch loop fields +0xc(+0xd)/+0x10/+0x14."""
    if not p["loop"]: return (False, 0, HI_NONE)
    if p.get("rev"):                                       # 0x166c30: [start, PU+0xb0)
        s = max(p["start"], 0); h = max(p["rev_hi"], 0)
        if h - s < LOOP_MIN: return (False, None, None)
        return (True, s, h)                                # h > s here: 0xde57c and 0xde4d8 accept
    ls = max(p["loop_start"], 0); e = max(p["end"], 0)
    if e - ls < LOOP_MIN: return (False, None, None)        # dfe24(0): lo/hi left as they were
    lo = ls; hi = e if e > ls else HI_NONE
    return (hi > lo, lo, hi)


class Engine(SE.Engine):
    """scratch_engine.Engine with the 0xde7bc loop wrap (forward)."""
    def render_loop(self, xs, I, n, loop, split=True, wrap_to_start=None, reset_frac_on_wrap=False,
                    end_inclusive=False, xfade=0, self_frac=False, rev_wrap_to=None, rev_bound_le=False,
                    mirror=None):
        """Returns (L, R, I_end, ipos list, wraps). loop = (enabled, lo, hi); split = this is a per-block call of
        0x167350 (False in the voice-start block). The other keyword arguments are the alternative explanations of
        A-H007/A-H008 (all off = 1.60); self_frac = each frame interpolates with its own fraction; rev_wrap_to = the
        reverse wrap target (None: hi - 1); rev_bound_le = reverse wrap when I <= lo (planted off-by-one);
        mirror = c: a reverse frame is read as a FORWARD read of the mirrored sample x'(j) = x(c - j) at the mirrored
        position (I' = c - I - 1, same fraction; alternative (d))."""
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
                if rev:                                   # 0xdea4c: I -= 1; +0xd and I < lo -> I = hi - 1
                    I -= 1
                    if en and (I <= lo if rev_bound_le else I < lo):
                        I = (hi - 1) if rev_wrap_to is None else rev_wrap_to
                        wraps.append(k)
                        if reset_frac_on_wrap: f = F(0.0)
                    continue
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
            g = self.G if I >= 0 else F(0)
            xsk = xs
            if rev and mirror is not None:                # alternative (d): forward read of a mirrored buffer
                xsk = tuple((lambda x: (lambda j: x(mirror - j)))(x) for x in xs)
                I = mirror - I - 1; rev_k = False
            else:
                rev_k = rev
            if not rev_k:
                if f < SE.HALF: t = F(float(f) * 2.0); s0 = 2 * I - 1
                else: t = F((float(f) - 0.5) * 2.0); s0 = 2 * I
            else:
                if f > SE.HALF: t = F((1.0 - float(f)) * 2.0); s0 = 2 * I - 1
                else: t = F((0.5 - float(f)) * 2.0); s0 = 2 * I
            for ch in (0, 1):
                x = xsk[ch]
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
        self.lastdir = False                                      # PU+0x128 (= not reverse, set at voice start)

    def set_reverse(self, rev):
        """Mid-voice reverse toggle: 0x165a2c (or 0x165954 on the audio thread) writes PU+0x96 live. The next block
        (0x167424) sees the direction differ from PU+0x128 and, with loop on, disables the loop for that block
        (0x1675f4 dfe24(0)) after 0x166b04 has set lo/hi for the new direction; the read position carries."""
        self.p["rev"] = bool(rev)

    def _rate(self):
        """0x167ff8 mode 0: the ratio, sign bit flipped when PU+0x96 (reverse) is set."""
        return F(-self.ratio) if self.p["rev"] else self.ratio

    def set_pitch(self, cents):
        """Stretch setter, mode 0, on an idle track (scratch_engine.Track.setter semantics for mode 0)."""
        _, self.ratio = SE.pitch_ratio(self.c, 0, cents)

    def trigger(self, start, loop_start, length, loop_on, onset=ONSET, rev=False):
        p = voice_params(start, loop_start, length, loop_on, self.len, rev)
        d = self.alt.get("end_off_by", 0)
        if d: p["end"] += d
        self.p = p; self.onset = onset

    def _cfg(self, dirchg=False):
        p = self.p
        if p["rev"] and self.alt.get("rev_fwd_region"):          # alternative: reverse loops over [loop start, end)
            p = dict(p, rev=False)
        en, lo, hi = loop_config(p)
        if lo is None: lo, hi = self.lcfg[1], self.lcfg[2]
        if dirchg and p["loop"]: en = False                       # 0x16746c -> 0x1675f4: dfe24(0) for this block
        self.lcfg = (en, lo, hi)
        return self.lcfg

    def _engine(self, xs, n, split, dirchg=False):
        a = self.alt
        L, R, self.I, ipos, wraps = self.e.render_loop(
            xs, self.I, n, self._cfg(dirchg), split=split, self_frac=a.get("self_frac", False),
            wrap_to_start=(self.p["start"] if a.get("wrap_to_start") else None),
            reset_frac_on_wrap=a.get("reset_frac"), end_inclusive=a.get("end_inclusive"), xfade=a.get("xfade", 0),
            rev_wrap_to=(self.p["rev_hi"] if a.get("rev_wrap_hi") else None), rev_bound_le=a.get("rev_bound_le", False),
            mirror=a.get("mirror"))
        if not self.p["loop"]:                                   # 0x1664a0 then 0x167710
            if self.p["rev"]:                                    # 0x166518 / 0x1678ac: bound = start
                s = self.p["start"]
                if self.I < s:
                    hit = [k for k in range(n) if ipos[k] == s]
                    if hit:
                        for k in range(hit[-1] + 1, n): L[k] = F(0.0); R[k] = F(0.0)
                if self.I <= s: self.sounding = False
                return L, R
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
            self.sounding = True
            if self.p["rev"]:                                     # 0x166f18: reverse starts at the end point
                self.I = self.p["end"] + self.alt.get("rev_first_off", 0)
            else:
                self.I = self.p["start"]
            self.lastdir = self.p["rev"]                          # 0x166f0c: PU+0x128
            self.e.set_rate(self._rate())                         # rate push at voice start (0x166f1c)
            l, r = self._engine(xs, N - o, False)
            L[o:] = l; R[o:] = r
        elif self.sounding:
            chg = self.p["rev"] != self.lastdir; self.lastdir = self.p["rev"]   # 0x167424-0x167450
            self.e.set_rate(self._rate())                         # per-block push (0x167454)
            L, R = self._engine(xs, N, True, chg)
        if self.I < 0 and not self.alt.get("no_neg_wrap"):        # 0x1677cc / 0x167890: PU+0x98 (the next block's
            end = self.p["end"]                                   # start position) = newpos + end if -newpos < end,
            self.I = self.I + end if -self.I < end else 0         # else 0 (block-quantised; reverse below frame 0)
        v = self.vol
        return [F(x * v) for x in L], [F(x * v) for x in R]
