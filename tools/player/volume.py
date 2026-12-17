# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Volume index ("velocity") of one 1.60 sample track (A-H010): what feeds the Amplifier volume latch. Extends
tools/player/envelope.py (A-H009), whose volume law 0x3492f8 (A-F056) and envelope stages are reused unchanged.

In 1.60 the PlayerUnit calls the volume index "velocity" (assert texts in 0x16435c / 0x1642ac; the UI row is
"AMP ENVELOPE > VELOCITY"); there is no second, separate velocity gain on the sample path. This is VELOCITY (MIDI CC 26),
not the track VOLUME: VOLUME (CC 7) is the mixer fader after the voice, tools/player/volume_cc.py (A-F085, A-F086).

Laws (1.60 addresses; static source, checked frame-by-frame in emulation by tools/player/verify/check_volume.py):
  * PPM trigger-apply 0x15f5cc, only for trigger types with bit 2 (FULL start 0x15f788 -> 0x15edec) or with bit 0 when
    AmpEnvelopeData bRetriggerMode (+0x46) != 0 (gate 0x15f6ac / 0x15f6b8 / 0x15f6c0; A-H010 round 2):
        PU+0x19c = lock4 if (PPM+0x6c flag and PPM+0x68 != -32768) else AmpEnvelopeData volumeIndex (+0x40)
    via the direct setter 0x1642a4 (plain store, no clamp). Other types (2, 8, 10, and 9/11 with bRetriggerMode 0)
    leave PU+0x19c unchanged. The lock flag +0x6c is cleared by every apply, gated or not (0x15f640);
    the lock value is written by the PPM slot-4 receiver 0x156f48 (raw int, flag = 1).
  * LFO term PU+0xd4, PlayerUnit::setVelocityNorm_lfo 0x1642ac (norm x, softfp in r1):
        t = trunc(f32(x * 127.0f)) (vcvt.s32.f32);  x >= 0: min(t, 127);  x < 0: max(t, -127)
    (|x| > 1 only logs an assert and continues).
  * PlayerUnit::Lfo2velo 0x16435c at the Amplifier trigger (0x167abc / 0x167b54, the same frame as c97dc):
        Amplifier +0x80 = clamp(PU+0x19c + PU+0xd4, 0, 127)   (signed int; an index outside 0..127 only asserts)
    c97dc then latches +0xb8 = f64(0x3492f8(+0x80)); the render multiplies by it last (A-F053). Nothing re-reads
    PU+0x19c / PU+0xd4 / +0x80 during a voice: a change takes effect at the next Amplifier trigger, evaluated at the
    trigger frame (which is in the next block when offset + 44 >= 64).
  * setVelocity_PUnit 0x1641d0 (thread-aware; posts a task 0x164294 otherwise) stores the same PU+0x19c; it has no
    direct caller in 1.60 and any value it stores is overwritten by the next trigger-apply.
  * AmpEnvelopeData bVelocityEffective (+0x45) does not reach the gain: PPM 0x15a510 copies it to PU+0x1d5, which no
    instruction reads; it gates lock 4 upstream in RealtimeTriggerHandler::triggerSoundInternal 0x16b768 (static only).
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import envelope as EV                              # noqa: E402

f32 = EV.f32
EMPTY = -32768
load_tables = EV.load_tables
volume = EV.volume


def s32(x):
    x &= 0xffffffff
    return x - (1 << 32) if x & 0x80000000 else x


def lfo_index(x, alt=None):
    """0x1642ac: LFO norm -> PU+0xd4."""
    v = f32(f32(x) * 127.0)
    t = int(v) if v == v else 0                     # vcvt.s32.f32: toward zero, saturating
    t = max(-(1 << 31), min((1 << 31) - 1, t))
    return min(t, 127) if f32(x) >= 0.0 else max(t, -128 if (alt or {}).get("lfo_floor128") else -127)


def lfo2velo(v, lfo, alt=None):
    """0x16435c: clamp(PU+0x19c + PU+0xd4, 0, 127)."""
    alt = alt or {}
    if alt.get("lfo_ignored"): lfo = 0
    s = s32(v + lfo)
    if alt.get("no_clamp"): return s
    hi = 126 if alt.get("clamp126") else 127
    s = hi if s >= hi else s
    return max(s, 0)


class Amp(EV.Amp):
    """envelope.Amp whose volume index is taken from the owning Player at the Amplifier trigger."""
    def __init__(self, owner, alt=None):
        super().__init__(alt.get("env_alt") if alt else None)
        self.owner = owner

    def trigger(self, env, full):
        super().trigger(dict(env, volume=0), full)
        self.vol = self.owner.trigger_gain()


class Player(EV.Player):
    """envelope.Player + PPM lock 4, PU+0x19c, PU+0xd4. env['volume'] = AmpEnvelopeData volumeIndex (+0x40).
    alt: None = the 1.60 law, or a dict naming deliberately different laws (alternatives / planted errors)."""

    def __init__(self, env, start=0, alt=None):
        super().__init__(env, start)
        self.alt = alt or {}
        self.amp = Amp(self, self.alt)
        self.amp.set_curve("attack", env.get("acurve", 0)); self.amp.set_curve("release", env.get("rcurve", 0))
        self.amp40 = env["volume"]; self.velo_eff = env.get("velo_eff", 1)
        self.lock = EMPTY; self.lock_flag = False
        self.pu19c = 0; self.lfo = 0

    def trigger_gain(self):
        a = self.alt
        if a.get("velocity_gate") and not self.velo_eff and self._used_lock:     # planted: flag gates the lock
            idx = lfo2velo(self.amp40, self.lfo, a)
        else:
            idx = lfo2velo(self.pu19c, self.lfo, a)
        g = volume(idx)                                  # (alternative no_clamp: 0x3492f8 returns 1.0 outside 1..126)
        if a.get("lock_multiplies") and self._used_lock:
            g = f32(g * volume(lfo2velo(self.amp40, 0)))
        if a.get("velocity_curve") and self._used_lock:
            v = max(0, min(127, self.pu19c)); g = f32(g * f32((v / 127.0) ** 2))
        return g

    def event(self, ev):
        k = ev[0]
        if k == "amp40": self.amp40 = ev[1]; self.env = dict(self.env, volume=ev[1])
        elif k == "amp45": self.velo_eff = ev[1]
        elif k == "lock4": self.lock = s32(ev[1]); self.lock_flag = True
        elif k in ("pu19c", "setvel"): self.pu19c = s32(ev[1])
        elif k == "lfo": self.lfo = 0 if self.alt.get("lfo_ignored") else lfo_index(ev[1], self.alt)
        elif k == "trig": self.dispatch(ev[1], ev[2])
        else: raise ValueError(ev)

    _used_lock = False

    def _apply(self):                                  # PPM 0x15f5cc: idx-4 apply, then the inherited trigger latch
        if self.latch is not None:
            o, t = self.latch
            if (t & 4) or ((t & 1) and self.env.get("bRetriggerMode")) or (t != 0 and self.alt.get("apply_every")):
                use = self.lock_flag and self.lock != EMPTY
                self._used_lock = use
                self.pu19c = self.lock if use else self.amp40
            self.lock_flag = False
        super()._apply()

    def render(self):
        out = super().render()
        if self.alt.get("per_block") and self.amp.st != self.amp.IDLE:   # alternative: volume read every block
            self.amp.vol = self.trigger_gain()
        return out


def model_env(e):
    """check_volume.py case env (envelope indices) -> envelope.Player env (norms, as AmpEnvelopeData holds them)."""
    return {"attack": e["attack"] / 127.0, "hold": e.get("hold", 127) / 127.0, "release": e["release"] / 127.0,
            "volume": e["volume"], "bRetriggerMode": e.get("bRetriggerMode", 1), "start": 0,
            "velo_eff": e.get("velo_eff", 1)}


def run(case, alt=None):
    """case: {'env', 'nblk', 'sched': {block: [event, ...]}} as in check_volume.py; returns interleaved f32 bytes."""
    p = Player(model_env(case["env"]), 0, alt=alt); out = bytearray()
    for b in range(case["nblk"]):
        for ev in case["sched"].get(b, []): p.event(ev)
        for fr in p.render(): out += struct.pack("<ff", *fr)
    return bytes(out)
