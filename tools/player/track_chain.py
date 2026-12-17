# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""One sample track from the voice to the bus input, across a scene change (A-H019): scene_xfade (PlayerUnit) then the
TrackUnit mixer chain (routing mode 0), firmware 1.60.

TrackUnit part ported from the effects study's model tools/fx/track_mix.py (F095-F101, same app,
SHA-256 3d1392a6...5464; own code there too), reduced to routing mode 0 without inserts, plus the scene-change law found here:

  * The TrackUnit is itself an IScenePatternSwitchListener (sub-object +0x98, vtable 0x864ef4 slot 2 thunk 0x1cc1b8 ->
    0x1cc1c0).  ScenePatternSwitcher::switchSync 0x18bbb8 writes the scene cell, then calls every listener's slot 3
    (interface default 0xc6e98 -> slot 2 with (prevScene, prevPattern, offset)); the PPM (A-H017) and the TrackUnit are both
    on that path.  0x1cc1c0 returns if the new scene == prevScene or the gate TU+0x60c == 0; otherwise it re-applies the new
    scene's prj::TrackData (SwitchableObject<prj::TrackData,17> at TU+0xc4): track type (+0x24, 0x1cb584), trigger mode
    (+0x28, 0x1c9a64), choke group (+0x2c, 0x1c9e2c), and tail-calls 0x1c8634(TU, offset), which writes the three
    parameter structs: TU+0x120 volume <- TrackData+0x30, TU+0x11c pan <- +0x34, TU+0x124 send <- (+0x68)[0]+0x28, each
    clamped to the struct range, with useAlt = 0 (a p-lock alt value is dropped) and sample offset = the scene offset.
  * So the mixer change at a scene is the ordinary 100-sample linear GainSmoother ramp (fader, pan L/R, send), starting at
    the scene offset (counted from the block start; offsets >= 64 carry into the next blocks), only for values that
    differ.  The voice side is scene_xfade (44-sample Amplifier close from the offset, swap at offset + 44).
  * Mute: TrackUnit::processBlock calls 0x1ca3c8 every block, which reads the CURRENT scene's TrackData+0x39 (mute) and
    +0x24 ("Midi"), so a per-scene mute takes effect at the start of the first block processed after the switch (block
    granularity, not at the offset), through the 128-sample MuteSmoother.  Mute is applied after the player: the voice
    keeps running while muted.
Signal flow per block (64 frames): PlayerUnit -> main L/R (ch0/1); copy -> ch4/5 (Mute#2 closed in mode 0); Pan; Mute#1;
copy -> ch2/3 x send (VolumeKnob = table x 0.5); main x fader (VolumeFader = table).  F() = round to float32.
"""
import ctypes, math, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import scene_xfade as SX                           # noqa: E402

N = 64
_cf = ctypes.c_float


def F(x): return _cf(x).value


TINY = 1.1754943508222875e-38


def ftz(x):
    return math.copysign(0.0, x) if (x != 0.0 and abs(x) < TINY) else x


def neon_mul(x, g): return ftz(F(ftz(x) * ftz(g)))


def vec_mul(c, pos, k, g):
    """FloatVectorOperations::copyWithMultiply 0x5792c8: 4*(k//4) samples in NEON lanes (flush to zero), k % 4 in VFP."""
    nv = 4 * (k // 4)
    for i in range(pos, pos + nv): c[i] = neon_mul(c[i], g)
    for i in range(pos + nv, pos + k): c[i] = F(c[i] * g)


_LOW_DB = {1: -54, 2: -50, 3: -48, 4: -46, 5: -45, 6: -44, 7: -43, 8: -42, 9: -41}


def volume_table():
    """Fader table 0x83e050 (F096): 0 -> 0; 1..9 fixed dB; 10..100 (i/100)^2; 101..127 2^(ln(i/100)/ln 1.27)."""
    t = [0.0] * 128
    for i in range(1, 128):
        if i < 10: t[i] = F(10.0 ** (_LOW_DB[i] / 20.0))
        elif i <= 100: t[i] = F((i / 100.0) ** 2)
        else: t[i] = F(2.0 ** (math.log(i / 100.0) / math.log(1.27)))
    return t


VOLUME_TABLE = volume_table()


def fader_gain(i): return VOLUME_TABLE[i]
def knob_gain(i): return F(VOLUME_TABLE[i] * 0.5)


def pan_gains(p, alt=None):
    """Pan 0xe9594 (F097): linear balance, 0 dB centre.  alt 'const_power': sin/cos law (rejected alternative)."""
    p = int(p)
    if alt and alt.get("const_power"):
        th = (p + 64) / 128.0 * math.pi / 2
        return F(math.cos(th) * math.sqrt(2.0)), F(math.sin(th) * math.sqrt(2.0))
    if p < 0: return 1.0, F(float(p + 64) * 0.015625)
    if p > 0: return F(float(64 - p) * 0.015625), 1.0
    return 1.0, 1.0


class Smoother:
    """GainSmoother (0x24 bytes; ctor 0xe8900, setTarget 0xe895c, apply 0xe89f0 / 0xe8f10): linear, `length` samples,
    step = F((target - cur) * F(1/length)), gain used then incremented, gain := target at the end; starts after `offset`."""
    def __init__(self, length, init=1.0):
        self.length = length if length > 0 else 1
        self.inv = F(1.0 / float(length)) if length > 0 else 1.0
        self.step = 0.0; self.target = F(init); self.cur = F(init)
        self.count = 0; self.offset = 0; self.flag = 1; self.state = 0

    def set_target(self, t, force=1, offset=0):
        t = F(t)
        if not self.flag and force: return
        if self.target == t: return
        self.step = F(F(t - self.cur) * self.inv)
        self.target = t; self.count = self.length; self.offset = offset
        self.state = 2 if offset > 0 else 1
        self.flag = force

    def apply(self, chans):
        n = len(chans[0]); pos = 0
        while n:
            if self.state == 2:
                k = n if self.offset >= n else self.offset
                for c in chans: vec_mul(c, pos, k, self.cur)
                if self.offset >= n:
                    self.offset -= n; return
                pos += k; n -= k; self.offset = 0; self.state = 1
                continue
            if self.state == 1:
                g = self.cur
                k = n if self.count > n else self.count
                for i in range(pos, pos + k):
                    for c in chans: c[i] = F(c[i] * g)
                    g = F(g + self.step)
                pos += k; n -= k
                if self.count > k:
                    self.count -= k; self.cur = g; return
                self.cur = self.target; self.count = 0; self.state = 0; self.step = 0.0; self.flag = 1
                continue
            for c in chans: vec_mul(c, pos, n, self.cur)
            return


class MuteSmoother:
    """MuteSmoother (0x20 bytes; ctor 0xe7fd8, setMuted 0xe8050, apply 0xe808c): linear fade of `length` samples
    (step +-F(1/length), gain used then incremented in float), reversal mid-fade restarts from the current gain with
    counter = length - counter; when fully muted the buffer is cleared, when fully open it is left untouched."""
    def __init__(self, length=128, on=False):
        self.length = length if length > 0 else 1
        self.inv = F(1.0 / float(length)) if length > 0 else 1.0
        self.counter = 0; self.muted = not on
        if on: self.step = -self.inv; self.g = 1.0; self.state = 0
        else: self.step = self.inv; self.g = 0.0; self.state = 2

    def set_muted(self, m):
        m = bool(m)
        if self.muted == m: return
        self.step = -self.inv if m else self.inv
        self.muted = m; self.counter = self.length - self.counter; self.state = 1

    def apply(self, chans):
        n = len(chans[0]); pos = 0
        while n:
            if self.state == 0: return
            if self.state == 2:
                for c in chans:
                    for i in range(pos, pos + n): c[i] = 0.0
                return
            k = n if self.counter >= n else self.counter
            g = self.g
            for i in range(pos, pos + k):
                for c in chans: c[i] = F(c[i] * g)
                g = F(g + self.step)
            if self.counter >= n:
                self.counter -= n; self.g = g; return
            pos += k; n -= k; self.counter = 0
            if self.muted: self.state = 2; self.g = 0.0
            else:
                self.state = 0; self.g = 1.0; return


class Track:
    """TrackUnit::processBlock 0x1ca58c, routing mode 0, no inserts.  fader / send 0..127, pan -64..64, main_on = Mute#1
    open (0x1ca3c8: gate set, TrackData+0x39 == 0, type not Midi); Mute#2 (ch4/5) stays closed in mode 0.
    The smoothers start at 1.0 and both MuteSmoothers muted (ctor state), as in the real objects."""
    RAMP = 100

    def __init__(self, fader=100, pan=0, send=0, main_on=True, alt=None):
        self.alt = alt or {}
        self.fader, self.pan, self.send = fader, pan, send
        self.fader_off = self.pan_off = self.send_off = 0
        self.sm_fader = Smoother(self.RAMP); self.sm_pan_l = Smoother(self.RAMP); self.sm_pan_r = Smoother(self.RAMP)
        self.sm_send = Smoother(self.RAMP)
        ml = self.alt.get("mute_len", 128)
        self.mute_main = MuteSmoother(ml, on=False); self.mute_pre = MuteSmoother(ml, on=False)
        self.main_on = main_on

    def set(self, fader=None, pan=None, send=None, offset=0):
        if fader is not None: self.fader, self.fader_off = fader, offset
        if pan is not None: self.pan, self.pan_off = pan, offset
        if send is not None: self.send, self.send_off = send, offset

    def process(self, src_l, src_r):
        L = [F(x) for x in src_l]; R = [F(x) for x in src_r]
        pre_l, pre_r = L[:], R[:]
        self.mute_pre.set_muted(True); self.mute_pre.apply([pre_l, pre_r])
        gl, gr = pan_gains(self.pan, self.alt)
        self.sm_pan_l.set_target(gl, 1, self.pan_off); self.sm_pan_r.set_target(gr, 1, self.pan_off)
        self.sm_pan_l.apply([L]); self.sm_pan_r.apply([R])
        self.mute_main.set_muted(not self.main_on); self.mute_main.apply([L, R])
        s_l, s_r = L[:], R[:]
        self.sm_send.set_target(knob_gain(self.send), 1, self.send_off); self.sm_send.apply([s_l, s_r])
        self.sm_fader.set_target(fader_gain(self.fader), 1, self.fader_off); self.sm_fader.apply([L, R])
        self.fader_off = self.pan_off = self.send_off = 0
        return [L, R, s_l, s_r, pre_l, pre_r]


def _clamp(v, lo, hi):            # 0x1c8634: v < lo -> lo; v >= hi -> hi (inclusive range)
    return lo if v < lo else (hi if v >= hi else v)


# parameter-struct clamps +0x1c/+0x20 = (range start, range end - 1) from the struct ctor 0x1c3b70: volume/send {0,128} -> 0..127,
# pan {-64,65} -> -64..64 (read back from the real structs by the check)
VOL_RANGE, PAN_RANGE = (0, 127), (-64, 64)


def run(scenes, tracks, sched, nblk, alt=None, sx_alt=None):
    """scenes {k: (env, sample_fn)} as scene_xfade.run; tracks {k: dict(fader, pan, send, mute)} = per-scene prj::TrackData;
    sched {block: [events]} before that block: player events as scene_xfade.run (("scene", offset[, new]) also applies the
    TrackUnit law), ("mute", scene, 0|1) writes that scene's TrackData mute.  Returns a list of blocks, each the 6 channels
    [main L, main R, send L, send R, pre L, pre R] (floats).
    alt (rejected alternatives): no_scene_params, ramp_at_swap (ramp from offset+44), params_at_block_start, fade_in_128
    (extra 0->1 ramp from the swap point), dip_100 (1->0->1 V of 100 samples centred on the swap point), const_power,
    mute_len."""
    alt = alt or {}
    tracks = {k: dict(v) for k, v in tracks.items()}
    raw, wr = SX.run(scenes, {b: [ev for ev in evs if ev[0] != "mute"] for b, evs in sched.items()}, nblk, sx_alt)
    fr = struct.unpack("<%df" % (len(raw) // 4), raw)
    cur = 0
    t0 = tracks[0]
    T = Track(t0["fader"], t0["pan"], t0["send"], not t0.get("mute", 0), alt)
    env_gain = {}                                   # absolute frame -> extra gain (alternatives only)
    out = []
    for b in range(nblk):
        for ev in sched.get(b, []):
            if ev[0] == "scene":
                new = ev[2] if len(ev) > 2 else 1; o = ev[1]
                if new != cur:
                    td = tracks[new]
                    o_t = o
                    if alt.get("ramp_at_swap"): o_t = (o if 0 <= o < N else 0) + SX.CLOSE
                    if alt.get("params_at_block_start"): o_t = 0
                    if not alt.get("no_scene_params"):
                        T.set(fader=_clamp(td["fader"], *VOL_RANGE), pan=_clamp(td["pan"], *PAN_RANGE),
                              send=_clamp(td["send"], *VOL_RANGE), offset=o_t)
                    sw = b * N + (o if 0 <= o < N else 0) + SX.CLOSE
                    if alt.get("fade_in_128"):
                        for i in range(128): env_gain[sw + i] = F(i / 128.0)
                    if alt.get("dip_100"):
                        for i in range(-50, 50): env_gain[sw + i] = F(abs(i) / 50.0)
                    cur = new
            elif ev[0] == "mute":
                tracks[ev[1]]["mute"] = ev[2]
        T.main_on = not tracks[cur].get("mute", 0)
        L = list(fr[2 * N * b:2 * N * (b + 1):2]); R = list(fr[2 * N * b + 1:2 * N * (b + 1):2])
        for i in range(N):
            g = env_gain.get(b * N + i)
            if g is not None: L[i] = F(L[i] * g); R[i] = F(R[i] * g)
        out.append(T.process(L, R))
    return out, wr
