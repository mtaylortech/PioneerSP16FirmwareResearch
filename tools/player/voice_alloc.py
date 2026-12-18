# SP-16 firmware research, tools/player. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Voice allocation on the 1.60 sample tracks (A-H022): one voice per track, no shared pool, and what a trigger does
while the track's 44-sample close is still running.

Law (1.60 EP085_Main_R; docs/sample-player/README.md):
  * Allocation (static source).  HexaTrackAudioSystem graph build (vt slot 55, 0x1bc8d4) -> buildMultiTrackUnit
    0x1bc7c8 loops t = 0 .. sys+0x210 - 1 (16, from the LiveSamplerApplication config, `mov r6, #0x10` @0x571404) ->
    constructTrack 0x1bacec, which on every return path builds exactly one PlayerUnit (`new 0x1f0` + ctor 0x162f10
    @0x1bb56c, the ctor's only caller) and its PPM (ctor 0x15bea0 @0x1bb5a0).  The PlayerUnit ctor builds its own
    TimeStretchManager (0xdeb68 @0x1630ac, only caller) and Amplifier (0xc84e8 @0x1630c0, only caller).  The PPM ctor
    builds 16 sample readers (reader factory 0xbde18 -> PPM + 0xc8 + 0x20 k, k = 0..15); a reader reaches the
    PlayerUnit (+0xf4) through the PPM audio-source listener 0x15ff74 -> setSource 0x1633c8, never on a trigger.
    So: 16 sample tracks, polyphony 1 per track, nothing allocated or taken from a pool at trigger time.
  * Independence (emulated).  Several real PlayerUnits on one emulator: each track's output is bit-identical to the
    same track rendered alone; no heap access of one track touches another's objects; no global is written.
    `run_tracks` is therefore just one `double_step0.run` per track.
  * Trigger law, one track (emulated; the latch/Amplifier code is A-F099):  per block, the LAST FULL latched before
    the render wins (S-F051).  Let o be its offset (o < 0 or o >= 64 -> 0).
      - Amplifier not closing at the block start: close the current voice from o over 44 frames (gain g - (k+1) g/44),
        new voice at o + 44 (possibly in the next block: the voice is then "pending").
      - Amplifier closing at the block start (the previous FULL was at o_prev >= 21 of the previous block, so its close
        runs past this block's frame 0): the offset is ignored; c9bc0 restarts the count at 44 from frame 0 with the stored step
        (c90c4 does not recompute it), the pending voice of the previous FULL never starts (PU+0x154 is overwritten by
        c9c10 = the count 44), the new voice starts at frame 44 of this block.  The old voice's gain keeps falling
        linearly through zero for 44 more frames and ends at (o_prev - 64) / 44 (times the gain at the first close).
      - o_prev == 20 exactly (close ends on the block boundary, pending voice due at frame 0): not closing; the pending
        voice is still dropped (the new FULL's start frame o + 44 overwrites PU+0x154 before the voice render), so the
        track is silent from frame 0 to o + 44.
    A third FULL in the same block changes nothing (last latch wins, and while closing its offset is ignored); a FULL
    in the block after a restarted close is an ordinary retrigger (the restarted close ends inside its block at 44).

alt (alternative laws / planted errors, None = 1.60) for Track: all double_step0 alts plus
  restart_gain1   a FULL during a close restarts the close at gain 1 from its own offset (fresh step 1/44)
  start_o_plus44  a FULL during a close starts its voice at its own offset + 44 (not at frame 44)
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]
import double_step0 as D                            # noqa: E402

CLOSE = D.CLOSE
N = 64
load = D.load


class Amp(D.Amp):
    def close_at(self, o):
        a = self.alt
        if self.st == self.CLOSING and a.get("restart_gain1"):
            self.st = self.HOLD; self.g = 1.0; self.c0 = 1.0          # gain jumps back to 1, then an ordinary close at o
            return super().close_at(o)
        r = super().close_at(o)
        if self.st == self.CLOSING and a.get("start_o_plus44"):
            return o + CLOSE
        return r


class Track(D.Track):
    def __init__(self, c, env, xL, xR, cents=0, alt=None):
        super().__init__(c, env, xL, xR, cents, alt)
        amp = Amp(alt)
        amp.set_curve("attack", env.get("acurve", 0)); amp.set_curve("release", env.get("rcurve", 0))
        self.amp = amp


def run(c, env, xL, xR, cents, sched, nblk, alt=None):
    """One track: sched {block: [(offset, type)]} (type 15 = FULL) -> interleaved float32 bytes (L, R per frame)."""
    import struct
    p = Track(c, env, xL, xR, cents, alt); out = bytearray()
    for b in range(nblk):
        for ev in sched.get(b, []): p.dispatch(*ev)
        for fr in p.render(): out += struct.pack("<ff", *fr)
    return bytes(out)


def run_tracks(c, tracks, scheds, nblk, alt=None):
    """Several sample tracks: tracks[k] = dict(env, x=(xL, xR), cents); scheds[k] per track.  1.60 has no shared voice
    state, so each track is rendered on its own.  Returns {k: bytes}."""
    return {k: run(c, t["env"], t["x"][0], t["x"][1], t["cents"], scheds[k], nblk, alt) for k, t in enumerate(tracks)}


def expected_events(sched, n=N, close=CLOSE, alt=None):
    """The trigger law as numbers for one track (FULL triggers only).  Returns a list of dicts, one per block that has
    a FULL: block, offset used, closing (Amplifier still closing at the block start), close_start (absolute frame the
    close count starts), voice_start (absolute frame of the new voice), dropped (absolute start frame of the previous
    FULL's voice that never sounds, or None).  Voice starts are as seen at the PlayerUnit's new-voice site 0x166dc4.
    alt (rejected rules): "boundary_closing" (a close ending exactly on the block start still counts as closing),
    "pending_survives" (a pending voice still starts), "offset_honoured" (a FULL during a close starts at o + 44)."""
    alt = alt or ""; ev = []; close_end = None; close_from = None
    for b in sorted(sched):
        fulls = [o for (o, t) in sched[b] if t & 4]
        if not fulls: continue
        o = fulls[-1]                                   # last latch in the block wins (S-F051)
        if o < 0 or o >= n: o = 0
        bs = b * n
        closing = close_from is not None and close_from < bs < close_end      # close runs past the block start
        if alt == "boundary_closing": closing = close_from is not None and close_from < bs <= close_end
        dropped = close_end if (close_end is not None and close_end >= bs) else None   # pending start not reached
        if alt == "pending_survives": dropped = None
        cs, vs = (bs, bs + close) if closing and alt != "offset_honoured" else (bs + o, bs + o + close)
        ev.append(dict(block=b, offset=o, closing=closing, close_start=cs, voice_start=vs, dropped=dropped))
        close_from, close_end = cs, vs
    return ev


def voice_starts(sched, n=N, close=CLOSE, alt=None):
    """(block, frame) of every voice start the law predicts at 0x166dc4 (voices dropped before their start excluded)."""
    ev = expected_events(sched, n, close, alt)
    drop = {e["dropped"] for e in ev if e["dropped"] is not None}
    return [(e["voice_start"] // n, e["voice_start"] % n) for e in ev if e["voice_start"] not in drop]
