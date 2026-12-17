"""Glide on a 1.60 sample track: there is none. A trigger's pitch reaches the Scratch engine at once.

Own code (MIT, see LICENSE at the repository root), no firmware bytes; constants are read at run time from your own
1.60 EP085_Main_R through scratch_engine.load().

What A-H011 found (static-source; addresses in the 1.60 app):
  * "Glide" exists only as names: the MIDI-CC name list 0xf5bb14 built by the static initialiser 0x4c5a4 (128 entries
    of 0x1c bytes; CC 5 "Glide Mode Time", CC 65 "Glide On / Off", next to "Oscillator 1/2", "Arpeggiator", "Sub
    Level" - the list offered for TORAIZ AS-1 style CC output) and the GM name list 0xf5c918 (0x50ee4, "Portamento").
    Their only readers are the MIDI-track CC pickers MidiCc1/2ViewController::showMidiCcListPopup (0x264dfc,
    0x2697b4) and 0x2b68d0. "MULTI MODE FILTER GLIDE" is the MULTI MODE FILTER effect's parameter 3, downstream of the
    PlayerUnit; the Glide widgets (ParameterGlideWidget / ParameterGlideSendMasterWidget, "p5665_filglide.png") are
    UI boxes, most likely for that effect parameter (not traced to their parameter).
  * MIDI in: the CC dispatch table built by 0x145990 ([this+0x16c], 120 member pointers, called by 0x14689c) has no
    entry for CC 5; CC 65 goes to 0x14556c -> 0x144730 = effect slot 1 (FX2) parameter 2, not the PlayerUnit.
  * PlayerUnit pitch fields (+0xc0 cents, +0xc4, +0xc8 ratio, +0x170 voice pitch): every writer computes the final
    value at once (0x1648d4 = SEMI x CENT tables, 0x164ca4, 0x164b9c, 0x165210, ctor/reset). The rate push
    0x167ff8 -> 0xdf098 always passes flag 1 to 0xde328 -> Scratch slot 11 0xe02d0, which writes target +0x40 AND
    current +0x44, so the only ramp in the path - the per-call rate table 0xde63c (linear in ratio, step
    (target - current)/512, |step| >= 1/32767, recomputed only when the target changes) - is never engaged in mode 0.
    A flag-0 push to the Scratch object exists only in 0xdefb4 (mode-2 speed, flag = PU+0x94) and 0xdf020 (no
    static caller); 0xdfaf4 (flag 0) targets the FGPR, not the Scratch object.

Model (this file): the pitch of a trigger, by path, applied to scratch_engine.Track with no ramp:
  voice start (types with bit 4): pitch = pitch lock (lock 0, PPM+0x48) if set, else the pad pitch read by 0x15edec
      (type 4 path) - via PU+0x170 -> 0x1648d4 at the voice start (0x167030); the old voice's tail in the same block
      keeps the old rate, the new voice's first engine call already runs at the new rate.
  live change (type 8 with a pitch lock, no bit 4): 0x15f7f0 -> 0x1648d4 inside the render's trigger apply; the
      block's rate push (0x167454) sends it, so the first engine call of the dispatch block runs at the new rate.
Alternatives (for the checks; each is a glide the 1.60 player does NOT do): GLIDES below.
Evidence: experiments/A-H011-glide-160-20261216/ (check: verify/check_glide.py). Scope: mode 0 (Scratch engine); a
mode-2 speed push with no voice sounding (0xdefb4, flag = PU+0x94 = 0) can engage 0xde63c - static only, not modelled.
"""
import numpy as np
import scratch_engine as SE

F = np.float32


class GlideEngine(SE.Engine):
    """scratch_engine.Engine with an optional planted per-frame rate law (None = the 1.60 behaviour)."""
    def __init__(self, c):
        super().__init__(c)
        self.alt = None              # callable(engine, n) -> list of n float32 rates, or None

    def rate_table(self, n):
        if self.alt is not None:
            r = self.alt(self, n)
            if r is not None: return r
        return super().rate_table(n)


class Player:
    """Mode-0 PlayerUnit pitch paths over one persistent Scratch engine (scratch_engine.Track).
    glide: None (1.60) or a key of GLIDES with its parameter (frames / coefficient)."""
    def __init__(self, c, glide=None, gparam=None):
        self.c = c
        self.T = SE.Track(c); self.T.e = GlideEngine(c)
        self.glide, self.gparam = glide, gparam
        self.pending = None          # voice pitch waiting for the voice start (PU+0x170 / +0x174)

    def setter(self, mode, cents):
        self.T.setter(mode, cents)

    def _apply(self, cents):
        """0x1648d4 in mode 0: clamp +-2400, ratio = SEMI[i] x CENT[cents mod 100] (same law as 0x164ca4)."""
        prev = self.T.ratio
        self.T.cents, self.T.ratio = SE.pitch_ratio(self.c, 0, cents)
        if self.glide is not None and prev is not None and prev != self.T.ratio:
            GLIDES[self.glide](self, prev, self.T.ratio)

    def voice_pitch(self, cents):
        self.pending = cents

    def live_pitch(self, cents):
        """type-8 lock: applied now; pushed by the next block() (the dispatch block's push)."""
        self._apply(cents)

    def block(self):
        self.T.block()

    def new_voice(self, start=0, rev=False):
        if self.pending is not None:
            self._apply(self.pending); self.pending = None
        self.T.new_voice(start, rev)

    def render(self, xs, n):
        return self.T.render(xs, n)


# ---- planted glides (alternatives the checks must reject) ------------------------------------------------------
def _g_ratio512(p, r0, r1):
    """0xde63c engaged and kept: every push with flag 0 (linear in ratio, (target - current)/512 per frame)."""
    e = p.T.e; e.cur = F(r0); e.last_target = F(r0)
    p.T.push = lambda flag=1, T=p.T: (T.e.set_rate(T._rate(), 0) if T.mode in (0, 1) else None)


def _linear(p, r0, r1, frames, cents):
    import math
    st = {"k": 0}
    c0, c1 = 1200.0 * math.log2(float(r0)), 1200.0 * math.log2(float(r1))
    def alt(e, n, st=st):
        out = []
        for _ in range(n):
            k = st["k"]; st["k"] += 1
            if k >= frames: out.append(F(r1)); continue
            a = (k + 1) / frames
            out.append(F(2.0 ** ((c0 + (c1 - c0) * a) / 1200.0)) if cents else F(float(r0) + (float(r1) - float(r0)) * a))
        e.cur = out[-1]
        return out
    p.T.e.alt = alt


def _g_cents(p, r0, r1):
    _linear(p, r0, r1, p.gparam or 512, True)


def _g_ratio(p, r0, r1):
    _linear(p, r0, r1, p.gparam or 512, False)


def _g_onepole(p, r0, r1):
    k = F(p.gparam or 0.01); st = {"v": F(r0)}
    def alt(e, n, st=st):
        out = []
        for _ in range(n):
            st["v"] = F(st["v"] + F(F(r1 - st["v"]) * k)); out.append(st["v"])
        return out
    p.T.e.alt = alt


def _g_perblock(p, r0, r1):
    """ratio steps once per engine call over gparam calls (per-block update)."""
    nb = p.gparam or 4; st = {"k": 0}
    def alt(e, n, st=st):
        st["k"] += 1
        a = min(st["k"] / nb, 1.0)
        return [F(float(r0) + (float(r1) - float(r0)) * a)] * n
    p.T.e.alt = alt


GLIDES = {"ratio512": _g_ratio512, "cents_linear": _g_cents, "ratio_linear": _g_ratio, "one_pole": _g_onepole,
          "per_block": _g_perblock}
