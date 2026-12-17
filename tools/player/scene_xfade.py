# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Scene change on a sample track's voice (A-H017): the PlayerUnit "NextScene" path of 1.60.

It is not a crossfade.  A scene change closes the sounding voice with the Amplifier's 44-sample CLOSE (the same
primitive as a retrigger or a choke, c9bc0 / c9c10), starting at the scene offset, and at the end of the close swaps the
track to the new scene's sample, stretch settings and Amplifier flags/curves.  Nothing fades in: the voice is off after
the swap until the next trigger, which then plays the new scene's sample.

Where it lives (1.60 EP085_Main_R, static source; docs/sample-player/README.md):
  * PPM::onSceneAndPatternSwitched 0x15a510 (PlayerParameterManager vtable 0x84970c slot 19; listener thunk 0x15a508 in
    the secondary vtable 0x849870 slot 2): returns if loading (PPM+0x2ba/+0x2bb) or if arg1 == the PlaybackData
    objectIndex; otherwise reads the new scene's reader PPM+0xc8+32*scene (passed only if reader vt+0x18 != 0, else NULL),
    PlaybackData +0x34 / +0x38 ("Off" 0, "Resample" 1, else 2) / +0x48, AmpEnvelopeData +0x44 / +0x45 / +0x50 and
    +0x48 / +0x4c (== "Curve"), and calls 0x165ef8 (PU, reader, offset, ...), then clears the PPM lock bytes.
  * 0x165ef8 (PlayerUnit setNextScene): +0x1b4 = 1; +0x1b8 = offset (offset < 0 or >= PU+0x10c (block size) -> 0);
    +0x1c4 reader, +0x1c8 cents, +0x1cc speed, +0x1d0 mode, +0x1d4/+0x1d5/+0x1d6 flags, +0x1d8/+0x1dc curves.
  * render 0x167c00: after the latch apply, the stop request and the new-voice request, +0x1b4 -> 0x167e34: clear it,
    Amplifier close at +0x1b8 (c9bc0), +0x1bc = +0x1c0 = c9c10 (= +0x1b8 + 44, or 44 if the Amplifier is already
    closing).  +0x1bc != -1 also keeps an idle track out of the early return (0x167d14) and out of the no-source exit
    (0x167f24).
  * voice render 0x167710: 0 <= +0x1bc < n -> 0x167088 (before the new-voice test): +0x1bc = -1; the old voice renders
    frames [0, s) (if s != 0 and a voice plays); at s: clearSource 0x163634 (+0x94 = 0), setSource 0x163570(+0x1c4),
    stretch apply 0x164ca4(+0x1d0, +0x1c8, +0x1cc) with +0xb8 = 3; then only if a new voice is pending inside the block
    (+0x154 < n) does it start, at s (not at +0x154), on the new sample; otherwise frames [s, n) stay zero and +0x154 is
    not counted down.  +0x1bc >= n is counted down only by the normal path 0x167350 (not by the new-voice path 0x166dc4).
  * Amplifier stage 0x167924: 0 <= +0x1c0 < n -> render the Amplifier to s, then re-apply without a trigger:
    Amp+0xa8 = +0x1d4, c9c3c(+0x1d6), curves +0x98/+0x9c = +0x1d8/+0x1dc, both stages forced linear from the current gain
    (+0x11b = +0x11c = 1, steps recomputed), +0x80 = volume input (0x16435c) WITHOUT re-latching +0xb8; if an Amplifier
    trigger is pending inside the block (+0x18c < n) it fires at s; then the rest.  +0x1c0 >= n is counted down only when
    no trigger is pending in that block (0x167b84).

Model domain (what verify/check_scene_xfade.py compares bit-exact): mode 0 (TIME STRETCH OFF) in both scenes, pitch 0,
loop off, sample long enough, synthetic samples quantised to 1/65536 (pass-through voice model of tools/seq/voice_trigger,
see A-F076), FULL (15) / RELEASE (0) / HALF (11) steps, scene offsets 0..n-1 (out-of-range offsets -> 0).
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import choke as CH                                 # noqa: E402

EV = CH.EV
VT = EV.VT
f32 = VT.f32
CLOSE = VT.CLOSE


XF_LEN = 132                    # Amplifier +0x120 mixer ramp length (+0x10 after prepareToPlay, 44.1 kHz)


def vadd(a, b):                  # one NEON vadd.f32 lane (flush-to-zero)
    return EV.ftz(f32(EV.ftz(a) + EV.ftz(b)))


class Mixer:
    """Amplifier +0x120 object: out = dry*w + env*(1-w), w ramps linearly to the target (0 = enveloped, 1 = dry) over
    XF_LEN frames.  ca288 = set_target (at the end of every Amplifier render call, target = +0xa9 ? 1 : 0), ca478 = mix,
    ca644 = reset(0).  With w = 0 it only changes the sign of zero: (+-0) + env."""

    def __init__(self, alt=None):
        self.alt = alt or {}
        self.w = 0.0; self.tgt = 0.0; self.step = 0.0; self.cnt = 0; self.ramp = False
        L = self.alt.get("xf_len", XF_LEN)
        self.inv = f32(1.0 / L); self.L = L

    def reset(self, v=0.0):                                    # ca644
        self.w = v; self.tgt = v; self.step = 0.0; self.cnt = 0; self.ramp = False

    def set_target(self, t):                                   # ca288
        if t == self.tgt: return
        self.tgt = t; self.ramp = True; self.cnt = self.L
        self.step = f32(f32(t - self.w) * self.inv)

    def mix(self, x, e):                                       # ca478, one frame
        w = self.w; om = f32(1.0 - w)
        out = tuple(vadd(EV.vmul(a, w), EV.vmul(b, om)) for a, b in zip(x, e))
        if self.ramp:
            self.cnt -= 1
            if self.cnt <= 0: self.w = self.tgt; self.ramp = False; self.step = 0.0
            else: self.w = f32(w + self.step)
        return out


class Amp(CH.Amp):
    def scene_reapply(self, acurve, rcurve):
        """0x167970..0x167a18: curves from the new scene, both stages forced linear from the current gain (as the curve
        setters); +0x80 rewritten but +0xb8 (the latched volume) untouched -> self.vol unchanged."""
        alt = self.alt
        if alt.get("scene_retrigger"):            # alternative: the scene point is a full Amplifier trigger
            return
        self.acurve = acurve; self.rcurve = rcurve
        if alt.get("no_force_linear"): return
        self.f11b = True; self.f11c = True
        g = float(f32(self.g))
        self.ad = g; n = self.aN - self.ai; self.astep = (1.0 - g) / (float(n) if n > 0 else 1.0)
        self.rd = g; n = self.rN - self.ri; self.rstep = g / (float(n) if n > 0 else 1.0)


class Track(CH.Track):
    """One sample track (PlayerUnit + PPM latch) with scenes.  scenes {k: (env, sample_fn)}; scene 0 is current.
    alt (alternative laws / planted errors; None = the 1.60 law):
      instant      scene change is instantaneous: no close, new sample at the scene offset (deliberately failing case)
      close_len    close length other than 44            at_block_start  close starts at frame 0 (as a choke)
      fade_in      new voice continues from the swap point on the new sample (a real crossfade: old out, new in)
      no_gate      +0x1bc not looked at by the idle early return (the body does not run on an idle track)
      start_at_ic  a pending new voice starts at its own +0x154, not at the swap point
      count_always +0x1bc / +0x1c0 / +0x154 / +0x18c are counted down in every path (no stale counters)"""

    def __init__(self, scenes, alt=None):
        env, smp = scenes[0]
        super().__init__(env, smp, alt)
        self.amp = Amp(alt)
        self.amp.set_curve("attack", env.get("acurve", 0))
        self.amp.set_curve("release", env.get("rcurve", 0))
        self.scenes = scenes; self.cur = 0
        self.sc_req = None                       # +0x1b4 / +0x1b8 and the payload
        self.sc_v = -1; self.sc_a = -1           # +0x1bc / +0x1c0
        self.pay = None
        self.trig_env = env; self.trig_start = env.get("start", 0)
        self.mixer = Mixer(alt); self.a9 = 0            # Amplifier +0xa9 (set only through 0x164744 / the scene path)

    # ---- PPM side
    def scene(self, o, new):
        """PPM listener 0x15a510 -> 0x165ef8 (scene objectIndex already switched to `new`)."""
        if new == self.cur: return
        self.cur = new
        env, smp = self.scenes[new]
        self.env = env
        if not (0 <= o < self.n): o = 0
        self.sc_req = o
        self.pay = (smp, env.get("acurve", 0), env.get("rcurve", 0), env.get("b50", 0))

    def _apply(self):
        """PPM apply 0x15f5cc: only a trigger latch (FULL, or HALF with bRetriggerMode) loads the Amplifier parameters
        (PU+0x190..+0x19c) and, for FULL, the region; a RELEASE or other latch leaves those of a deferred trigger alone
        (held-out v1 finding: a RELEASE in the scene block must not refresh them from the new scene)."""
        if self.latch is not None:
            t = self.latch[1]
            if t & 4 or ((t & 1) and self.env.get("bRetriggerMode")) or self.alt.get("any_latch_reloads"):
                self.trig_env = self.env
                if t & 4 or self.alt.get("any_latch_reloads"): self.trig_start = self.env.get("start", 0)
        super()._apply()

    # ---- render 0x167c00
    def render(self):
        n = self.n; a = self.alt
        latch = self.latch; pend = (self.iclose, self.amp_at)
        self._apply()
        if self.stop_req == 2:                                         # 0x167db4..0x167dfc (choke.Track)
            self.stop_req = 0
            if latch is not None and latch[1] & 4:                     # same-block FULL: no voice start (+0x14c cleared),
                o = latch[0] if 0 <= latch[0] < n else 0               # but the Amplifier retrigger at o stays
                self.iclose = pend[0]; self.amp_at = o; self.amp_full = 1
            ic = self.amp.close_at(self.stop_off)
            self.stopcnt = ic if self.playing else -1
        elif self.stop_req == 1:
            raise NotImplementedError("stop with release (+0x1a4 = 1) is outside this model's domain")
        if self.sc_req is not None:                                    # 0x167e34
            o = 0 if a.get("at_block_start") else self.sc_req
            self.sc_req = None
            if a.get("instant"):
                self.sc_v = self.sc_a = o; self.inst = True
            else:
                ic = self.amp.close_at(o)              # close_len alt acts through choke.Amp
                self.sc_v = self.sc_a = ic
        gate = self.sc_v != -1 and not a.get("no_gate")
        if not self.playing and self.iclose == -1 and not gate and self.stopcnt == -1:   # 0x167d08 / 0x167e8c idle return
            if a.get("drop_stale"): self.amp_at = -1   # alternative (voice_trigger domain rule): +0x18c dropped
            self.written = False                       # 1.60: +0x188 cleared, +0x18c left as it is (stale, H038)
            if self.sc_v != -1 and a.get("no_gate"): self._count_down_idle()
            return [(0.0, 0.0)] * n
        self.written = True
        voice = self._voice_block()
        out = self._amp_block(voice)
        if self.stopcnt != -1:                                         # 0x167d84..0x167d9c, 0x167edc
            self.stopcnt -= n
            if self.stopcnt <= 0:
                self.playing = False; self.stopcnt = -1
                self.iclose = -1; self.amp_at = -1                     # 0x163230 (+0x154), 0x16327c (+0x18c)
                if not a.get("stop_keeps_scene"):                      # 0x1632c8: NextScene fields reset
                    self.sc_req = None; self.sc_v = -1; self.sc_a = -1
        return out

    def _count_down_idle(self):
        n = self.n
        self.sc_v = self.sc_v - n if self.sc_v >= n else -1
        if self.sc_v == -1: self._swap(); self.sc_a = -1

    def _swap(self):
        self.sample = self.pay[0]; self.playing = False

    def _voice_block(self):
        """0x167710: per-frame voice samples of this block (pass-through voice model)."""
        n = self.n; a = self.alt; v = []
        s = self.sc_v
        if 0 <= s < n:                                                 # 0x167088
            self.sc_v = -1
            for k in range(s): v.append(self._voice(k))
            if a.get("instant") or a.get("fade_in"):
                smp = self.pay[0]
                if a.get("fade_in") and self.playing:                  # alternative: the voice continues on the new sample
                    self.sample = smp
                    for k in range(s, n): v.append(self._voice(k))
                    self._tail_counts()
                    return v
            self._swap()
            ic = self.iclose
            if ic != -1 and (ic < n or a.get("count_always") and ic - n < 0):
                if a.get("start_at_ic") and ic > s:
                    v += [(0.0, 0.0)] * (ic - s); s0 = ic
                else:
                    s0 = s
                self.iclose = -1
                self.playing = True; self.frame_pos = self.trig_start
                for k in range(s0, n): v.append(self._voice(k))
            else:
                v += [(0.0, 0.0)] * (n - s)
                if a.get("count_always") and ic != -1: self.iclose = ic - n
            return v
        ic = self.iclose
        if ic != -1 and ic < n:                                        # 0x166dc4: new voice at ic (+0x1bc not counted)
            for k in range(ic): v.append(self._voice(k))
            self.playing = True; self.frame_pos = self.trig_start; self.iclose = -1
            for k in range(ic, n): v.append(self._voice(k))
            if a.get("count_always") and self.sc_v != -1: self.sc_v -= n
            return v
        for k in range(n): v.append(self._voice(k))                    # 0x167350
        self._tail_counts()
        return v

    def _tail_counts(self):
        n = self.n
        if self.sc_v != -1:
            self.sc_v -= n
            if self.sc_v < 0: self.sc_v = -1
        if self.iclose != -1:
            self.iclose -= n
            if self.iclose < 0: self.iclose = -1

    def set_a9(self, v):                                       # 0x164744 direct path -> c9c3c
        if self.a9 and self.amp.st == self.amp.IDLE: self.mixer.reset(0.0)
        self.a9 = v

    def _seg(self, voice, k0, k1, out):
        """One Amplifier render call c9068 on frames [k0, k1): envelope, then ca288(+0xa9) and the ca478 mix."""
        if k0 == k1: return
        self.mixer.set_target(1.0 if self.a9 else 0.0)
        for k in range(k0, k1):
            x = voice[k]
            e = self.amp.frame(x)
            out.append(e if self.alt.get("no_mixer") else self.mixer.mix(x, e))

    def _amp_block(self, voice):
        """0x167924 on the voice block."""
        n = self.n; a = self.alt; amp = self.amp; out = []
        s = self.sc_a; t = self.amp_at
        r3 = s != -1 and s < n
        r8 = t != -1 and t < n
        if r3:
            self._seg(voice, 0, s, out)
            if getattr(self, "inst", False):
                self.inst = False
                amp.st = amp.IDLE; amp.g = 0.0; amp.close = False; amp.start = False; amp.relpend = False
            ac, rc, b50 = self.pay[1:]
            if a.get("scene_retrigger"):
                amp.trigger(self.trig_env, 1)
            else:
                amp.scene_reapply(ac, rc)
            self.set_a9(b50)                                           # c9c3c(+0x1d6)
            self.sc_a = -1
            if r8:
                amp.trigger(self.trig_env, self.amp_full); self.amp_at = -1
            self._seg(voice, s, n, out)
            if not r8 and t != -1 and a.get("count_always"): self.amp_at = t - n
            return out
        if r8:
            self._seg(voice, 0, t, out)
            amp.trigger(self.trig_env, self.amp_full); self.amp_at = -1
            self._seg(voice, t, n, out)
            if a.get("count_always") and s != -1: self.sc_a = s - n
            return out
        self._seg(voice, 0, n, out)
        if s != -1:
            self.sc_a = s - n
            if self.sc_a < 0: self.sc_a = -1
        if t != -1:
            self.amp_at = t - n
            if self.amp_at < 0: self.amp_at = -1
        return out


def run(scenes, sched, nblk, alt=None):
    """scenes {k: (env, sample_fn)}; sched {block: [(offset, type) | ("scene", offset, new) | ("stop", offset) |
    ("setvol", v)]} in dispatch order before
    that block's render.  Returns interleaved float32 bytes (L, R per frame) and the per-block written flags."""
    p = Track(scenes, alt); out = bytearray(); wr = []
    for b in range(nblk):
        for ev in sched.get(b, []):
            if ev[0] == "scene": p.scene(ev[1], ev[2] if len(ev) > 2 else 1)
            elif ev[0] == "stop": p.stop(ev[1])                    # stop_PUnit(PU, o, false), as a choke
            elif ev[0] == "setvol": pass                           # PU+0x19c between triggers: no audible effect here
            elif ev[0] == "a9": p.set_a9(ev[1])
            else: p.dispatch(*ev)
        for fr in p.render(): out += struct.pack("<ff", *fr)
        wr.append(p.written)
    return bytes(out), wr
