# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Choke groups of the 1.60 sample tracks (A-H013).

Where it lives (1.60 EP085_Main_R, static source; see docs/sample-player/README.md):
  * value: TrackData +0x2c (`chokeGroup`; default -1 from 0x3487e8 via TrackData ctor 0x181ddc @0x18203c) and the
    TrackUnit copy TU+0x618 (ctor default -1 @0x1cd0a8, then TrackData+0x2c @0x1cd678).  ITrack (TU+0x80, vt 0x864e50)
    slot 0x44 = setChokeGroup (posted task / direct body 0x1c9e2c), 0x48 = getChokeGroup 0x1ce90c, 0x4c = range TU+0xbc.
  * setter 0x1c9e2c: v' = clamp(v, TU+0xbc, TU+0xc0) = clamp(v, -1, 7) (constructTrack 0x1bad0c..0x1bad1c passes {-1, 7});
    stores TU+0x618 and TrackData+0x2c; notifies the ITrack listeners (vt+8) only when old != requested v.
    UI (ModelInterface 0x2f8524) sends u - 1; its range 0x2f83bc is (lo + 1, hi + 1) = (0, 8): UI 0 = off, 1..8 = groups.
  * group test 0x1c3d38 (called once per Sequencer block from 0x1915c0, after the step dispatch, on Sequencer+0x1cc):
    input = the tracks that received a FULL step this block (processStep 0x19412c appends the track when the step
    type has bit 2 set, no duplicates), ITrack* of all 16 tracks.
      1. for each triggered track t (list order): g = getChokeGroup(t); skip g == -1; skip if muted (TrackData+0x39 via
         TU+0x90 vt+0x30 0x1c83ec); append t to group list G[g] (8 lists).
      2. for g in 0..7 with |G[g]| > 1: keep the lowest track index, every other triggered track of that group is choked.
      3. for t in 0..15: g = getChokeGroup(t); skip g == -1; skip t if it is in the triggered list; if G[g] is non-empty,
         t is choked (muted tracks are choked too; solo is not looked at).
      4. every choked t: ITrack vt+0xc (TU+0xc8 = PPM+0xc) -> vt+0x34 0x156adc -> stop_PUnit 0x16392c(PU, 0, false),
         direct (not posted): PU+0x1a4 = 2, PU+0x1ac = 0.
  * action (PlayerUnit render 0x167c00, after the PPM latch apply): +0x1a4 == 2 -> Amplifier close c9bc0 at +0x1ac = 0
    and c9c10 (close end, 44); the pending voice start (+0x14c) and the flag +0x188 are cleared; if a voice plays, the
    stop countdown +0x1b0 = 44, else -1.  After the block +0x1b0 -= n; <= 0 ends the voice (+0x94 = 0).
    A choked track that itself got a FULL step in the same block (it lost to a lower track of its group) gets no new
    voice, but the Amplifier retrigger the PPM apply set (+0x18c = step offset, triggerAmp 0x1641a4, read by 0x167948
    regardless of +0x188) still runs on the old voice until that voice ends at the block end (held-out finding, post hoc).
    So a choke is block-quantised: the choked track fades over frames 0..43 of the block in which the choking FULL step
    is dispatched, whatever that step's offset, with the same 44-sample CLOSE as a retrigger; then silence.

The envelope / close arithmetic is tools/player/envelope.py (A-H009) on tools/seq/voice_trigger.py.  Tables are read
from your own 1.60 app (envelope.load_tables).
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import envelope as EV                              # noqa: E402

VT = EV.VT
f32 = VT.f32
CLOSE = VT.CLOSE
NONE = -1                       # "no group" (TrackData default, setter minimum)
G_MIN, G_MAX = -1, 7            # TU+0xbc / TU+0xc0 from constructTrack
N_GROUPS = 8                    # group lists in 0x1c3d38 (loop 0x1c3f50..0x1c3f58)
N_TRACKS = 16                   # tracks scanned in 0x1c3d38 phase 3 (0x1c3ffc..0x1c4004)


def set_choke_group(v, lo=G_MIN, hi=G_MAX):
    """TrackUnit::setChokeGroup 0x1c9e2c: clamp to [lo, hi] (v < lo -> lo, v >= hi -> hi)."""
    return lo if v < lo else (v if v < hi else hi)


def ui_to_group(u):
    """ModelInterface::setChokeGroup 0x2f8524 passes UI value u - 1 to the setter."""
    return set_choke_group(u - 1)


def resolve(trig, groups, muted=None, alt=None):
    """0x1c3d38. trig: triggered track indices in list order; groups[t]: TU+0x618 for t in 0..15; muted[t]: bool.
    Returns the choked tracks in the order 0x1c3d38 calls stop on them."""
    alt = alt or {}
    muted = muted or [False] * N_TRACKS
    G = {g: [] for g in range(N_GROUPS)}
    if alt.get("none_is_group"): G[NONE] = []
    for t in trig:
        g = groups[t]
        if g == NONE and not alt.get("none_is_group"): continue
        if muted[t] and not alt.get("mute_ignored"): continue
        G[g].append(t)
    out = []
    for g in sorted(G):
        L = G[g]
        if len(L) > 1:
            cur = L[0]
            for t in L[1:]:
                if cur < t: out.append(t)
                else: out.append(cur); cur = t
    any_active = any(len(L) > 0 for L in G.values())
    for t in range(N_TRACKS):
        g = groups[t]
        if g == NONE and not alt.get("none_is_group"): continue
        if t in trig: continue
        if alt.get("any_group"):
            if any_active: out.append(t)
        elif len(G[g]) > 0: out.append(t)
    return out


class Amp(EV.Amp):
    """envelope.Amp with the close length as a parameter (alt close_len, default the app's +0x130 = 44)."""

    def close_at(self, o):                       # c9bc0, then c9c10
        L = self.alt.get("close_len", CLOSE)
        self.start = False; self.close = True; self.relpend = False; self.cnt = o; self.closecnt = L
        return L if self.st == self.CLOSING else o + L

    def _enter_close(self):
        L = self.alt.get("close_len", CLOSE)
        inv = VT.INV_CLOSE if L == CLOSE else f32(1.0 / L)
        if self.st == self.RELEASE: self.g = f32(self.g) * self.c0
        self.st = self.CLOSING; self.dstep = self.g * inv


class Track(EV.Player):
    """One sample track (PlayerUnit + PPM latch) with the stop request used by a choke.
    sample(j, ch) -> float32 voice sample of frame j (default voice_trigger.src_sample)."""

    def __init__(self, env, sample=None, alt=None):
        super().__init__(env, env.get("start", 0), alt=alt)
        self.amp = Amp(alt)
        self.amp.set_curve("attack", env.get("acurve", 0))
        self.amp.set_curve("release", env.get("rcurve", 0))
        self.alt = alt or {}
        self.sample = sample or VT.src_sample
        self.stop_req = 0; self.stop_off = 0; self.stopcnt = -1      # PU +0x1a4 / +0x1ac / +0x1b0
        self.cut_at = None

    def stop(self, o=0, release=False):          # stop_PUnit 0x16392c
        self.stop_req = 1 if release else 2
        self.stop_off = o if 0 <= o < self.n else 0

    def _voice(self, k):
        if not self.playing: return (0.0, 0.0)
        self.frame_pos += 1
        j = self.frame_pos
        return (self.sample(j, 0), self.sample(j, 1))

    def render(self):
        n = self.n; a = self.alt
        latch = self.latch; pend = (self.iclose, self.amp_at)
        self._apply()
        if self.stop_req == 2:                    # 0x167db4..0x167dfc
            self.stop_req = 0
            if latch is not None and latch[1] & 4:  # the +0x14c branch never runs: no voice start, but the PPM apply's
                o = latch[0] if 0 <= latch[0] < n else 0   # triggerAmp 0x1641a4 left +0x18c = o, +0x1a0 = 1: the
                self.iclose = pend[0]; self.amp_at = o; self.amp_full = 1   # Amplifier is still retriggered at o
            if a.get("hard_cut"):                 # alternative: output cut to zero at the stop offset
                self.cut_at = self.stop_off
            elif a.get("own_release"):
                self.amp.release_at(self.stop_off)
            else:
                ic = self.amp.close_at(self.stop_off)
                self.stopcnt = ic if self.playing else -1
        elif self.stop_req == 1:
            raise NotImplementedError("stop with release flag (+0x1a4 = 1) is not used by the choke path")
        if not self.playing and self.iclose == -1 and self.stopcnt == -1:     # idle early return
            self.amp_at = -1; self.written = False
            return [(0.0, 0.0)] * n
        self.written = True; out = []
        cut = getattr(self, "cut_at", None); self.cut_at = None
        ic = self.iclose if (self.iclose != -1 and self.iclose < n) else None
        aa = self.amp_at if (self.amp_at != -1 and self.amp_at < n) else None
        for k in range(n):
            if ic is not None and k == ic:
                self.playing = True; self.frame_pos = self.start
            if aa is not None and k == aa:
                self.amp.trigger(self.env, self.amp_full)
            if cut is not None and k >= cut:
                self.playing = False; self.amp.st = self.amp.IDLE; self.amp.g = 0.0; self.amp.close = False
                self.amp.start = False; self.amp.relpend = False
            out.append(self.amp.frame(self._voice(k)))
        if ic is not None: self.iclose = -1
        elif self.iclose != -1: self.iclose -= n
        if aa is not None: self.amp_at = -1
        elif self.amp_at != -1: self.amp_at -= n
        if self.stopcnt != -1:                    # 0x167d84..0x167d9c, 0x167edc
            self.stopcnt -= n
            if self.stopcnt <= 0: self.playing = False; self.stopcnt = -1
        return out


def run(tracks, groups, sched, nblk, muted=None, alt=None):
    """tracks {t: (env, sample)}; groups[t] for t in 0..15 (initial, after the setter clamp); sched {block: [event]},
    event = (t, offset, type) for a step dispatch, ("group", t, v) for setChokeGroup(v), ("mute", t, 0/1) for
    TrackData+0x39, applied in list order before the block's choke resolution.
    Returns {t: interleaved float32 bytes} and the list of (block, choked tracks).
    alt (alternative laws / planted errors, None = the 1.60 law): close_len, at_event (stop at the first choking step's
    offset instead of 0), hard_cut, own_release, any_group, none_is_group, mute_ignored."""
    alt = alt or {}
    groups = [set_choke_group(g) for g in groups]; muted = list(muted or [False] * N_TRACKS)
    P = {t: Track(env, smp, alt) for t, (env, smp) in tracks.items()}
    out = {t: bytearray() for t in P}; log = []
    for b in range(nblk):
        trig = []; first = None
        for ev in sched.get(b, []):
            if ev[0] == "group":
                groups[ev[1]] = set_choke_group(ev[2]); continue
            if ev[0] == "mute":
                muted[ev[1]] = bool(ev[2]); continue
            t, o, ty = ev
            if t in P: P[t].dispatch(o, 8 if muted[t] else ty)   # dispatcher 0x199ae0: type 8 to a muted track
            if ty & 4 and t not in trig:                          # processStep 0x19412c, FULL steps only
                trig.append(t)
                if first is None: first = o
        ch = resolve(trig, groups, muted, alt)
        log.append((b, ch))
        for t in ch:                                              # 0x1c3d38 -> stop_PUnit(PU, 0, false)
            if t in P: P[t].stop(first if alt.get("at_event") else 0)
        for t, p in P.items():
            for fr in p.render(): out[t] += struct.pack("<ff", *fr)
    return {t: bytes(v) for t, v in out.items()}, log
