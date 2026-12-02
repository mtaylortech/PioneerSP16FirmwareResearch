# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""Clean re-implementation (our own code) of how one latched step trigger becomes audio in a 1.60 sample track:
PlayerParameterManager latch -> PlayerUnit render (one voice, one Amplifier) at pitch 0 / no loop / no time-stretch mode.

Domain (what verify/H011_voice_trigger.py checks against the real code): 44.1 kHz, 64-sample blocks, PPM mode 0, pitch 0,
loop off, sample long enough that the voice never reaches its end, hold norm 1.0 (infinite hold), linear attack/release
curves (Amplifier +0x98 = +0x9c = 0, the ctor default), no LFO modulation, no tempo-synced envelope, no scene crossfade.

Laws (see kb/cycles/011.md, Worker):
  * one latch per track per block (PPM s3 0x1565f8 overwrites offset/type): the last dispatch before the render wins;
  * FULL (type bit 4: 15, 12): Amplifier "close" at offset o (c9bc0), iCloseSample = o + CLOSE (c9c10; = CLOSE if the
    Amplifier is already closing); the old voice keeps playing until iCloseSample, faded linearly to ~0 over CLOSE samples;
    the new voice starts at iCloseSample (possibly in a later block) at frame start+1, with a fresh attack;
  * HALF/envelope-only (types 11, 9 with bRetriggerMode): Amplifier retrigger at o without touching the sample position:
    attack index 0 -> back to hold at o (level = volume, release cancelled); attack index > 0 -> close at o, attack at o+CLOSE;
  * RELEASE (type 0): release starts at o if the Amplifier is in attack or hold;
  * other types (8, 10, and 11/9 without bRetriggerMode): no voice change.
  * closing law (c9c10 state 4 -> +0xd0): a FULL whose close arrives while the Amplifier is already closing gets
    iCloseSample = CLOSE counted from the block start, whatever its offset (e.g. FULL at 50 or 60 -> new voice at 44);
  * release-while-closing law (c9be4 acts only in attack/hold; +0x1a4 is cleared every render): a RELEASE that arrives
    while the Amplifier is closing (or idle) is dropped, it is not deferred;
  * idle early return (render 0x167d08 -> 0x167e8c..0x167ea4, round 2): after the latch is applied, if no voice is
    playing (+0x94 = 0) and no new voice is pending (+0x154 = -1; scene crossfade +0x1bc and stop countdown +0x1b0 are -1
    in this domain), the render returns before the voice render, the Amplifier render and the output copy. The pending
    Amplifier retrigger flag (+0x188) has already been cleared (0x167cf8..0x167d04), so a HALF/9 (or any non-voice-
    starting trigger) on a track that has no voice is ignored and the Amplifier does not advance; the output buffer is
    not written (render() reports written = False and returns zeros).
Arithmetic mirrors the VFP code: f32 products, double ramps (attack/release), f32 close-fade gain.

The three small envelope tables (attack / hold / release index -> time) are *read from the firmware file at run time*
(load_tables(path), path = your own copy of the 1.60 application, SHA-256 checked; default $SP16_APP); no firmware bytes are
stored in this file."""
import struct

N_BLOCK = 64
CLOSE = 44                      # Amplifier +0x130 after prepareToPlay (44 samples at 44.1 kHz)


def s32(u):
    u &= 0xffffffff
    return u - (1 << 32) if u & 0x80000000 else u


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


INV_CLOSE = f32(1.0 / 44.0)     # Amplifier +0x134 (float 1/44)
RINT = 6755399441055744.0       # 1.5 * 2**52: the code's round-half-even trick


def rint(x):
    return int((x + RINT) - RINT)


def src_sample(j, ch):
    """Synthetic, never-zero test sample (frame j, channel ch) used by the harness's reader stand-in."""
    v = (((j * 37) % 101) + 1) / 128.0
    return f32(v if ch == 0 else -0.5 * v)


# ------------------------------------------------------------------------------------------------ envelope parameter laws
TABLES = {}


def load_tables(path=None):
    """Attack table (+0x240) and hold/release table (+0x440) of the envelope time table at 0x8a8a08 (128 floats each), and
    the two time scales (literal pools of 0x348898 and 0x348f80). Read-only access to the firmware file."""
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify", "lib"))   # published layout
    import sp16img
    im = sp16img.Image(path) if path else sp16img.Image()
    fl = lambda a: struct.unpack("<f", struct.pack("<I", im.u32(a)))[0]
    TABLES["atk"] = [fl(0x8a8a08 + 0x240 + 4 * i) for i in range(128)]
    TABLES["rel"] = [fl(0x8a8a08 + 0x440 + 4 * i) for i in range(128)]
    TABLES["atk_scale"] = fl(0x3488d0)
    TABLES["rel_scale"] = fl(0x348fb8)
    # volume law segments of 0x3492f8: (first index, last index, base index, constant literal, slope literal)
    TABLES["vol"] = [(1, 8, 1, fl(0x3493b0), fl(0x3493b4)), (9, 14, 8, fl(0x3493c4), fl(0x3493c8)),
                     (15, 19, 14, fl(0x3493bc), fl(0x3493c0)), (20, 126, 19, fl(0x3493a8), fl(0x3493ac))]
    TABLES["vol0"] = fl(0x3493b8)


def norm_to_index(norm):
    """c8b2c / c8eb8: index = rint(f32(lo + norm * (hi - 1 - lo))), range (0, 128)."""
    return rint(f32(0.0 + f32(f32(norm) * 127.0)))


def attack_samples(idx):
    """0x348898 + 1 -> Amplifier +0xd4 (number of attack steps + 1)."""
    return rint(f32(TABLES["atk"][idx] * TABLES["atk_scale"])) + 1


def release_samples(idx):
    """0x348f80, then max(., CLOSE) in c97dc -> Amplifier +0xf4."""
    return max(rint(f32(TABLES["rel"][idx] * TABLES["rel_scale"])), CLOSE)


def volume(i):
    """0x3492f8: volume index (0..127) -> linear gain (piecewise linear, index 100 -> 0.76454055, 127 -> 1.0)."""
    if i == 0: return TABLES["vol0"]
    for lo, hi, base, c, s in TABLES["vol"]:
        if lo <= i <= hi: return f32(c + f32(float(i - base) * s))      # vmla.f32 (not fused)
    return 1.0


# ------------------------------------------------------------------------------------------------ Amplifier
class Amp:
    IDLE, ATTACK, HOLD, RELEASE, CLOSING = 0, 1, 2, 3, 4

    def __init__(self):
        self.st = 0; self.g = 0.0; self.c0 = 0.0
        self.close = False; self.start = False; self.relpend = False; self.cnt = 0
        self.closecnt = 0; self.dstep = 0.0
        self.ad = 0.0; self.astep = 0.0; self.ai = 0; self.aN = 1
        self.rd = 1.0; self.rstep = 0.0; self.ri = 0; self.rN = CLOSE
        self.vol = 0.0; self.atk_idx = 0

    # --- PlayerUnit -> Amplifier calls
    def close_at(self, o):                       # c9bc0, then c9c10 -> iCloseSample
        self.start = False; self.close = True; self.relpend = False; self.cnt = o; self.closecnt = CLOSE
        return CLOSE if self.st == self.CLOSING else o + CLOSE

    def release_at(self, o):                     # c9be4
        if self.st in (self.ATTACK, self.HOLD):
            self.start = False; self.relpend = True; self.cnt = o; self.ri = 0

    def trigger(self, env, full):                # setters 0x163b30/0x163d90/0x163ff0/0x16435c, then c97dc(amp, 0, full)
        self.atk_idx = norm_to_index(env["attack"])
        self.cnt = 0; self.start = True
        self.vol = volume(env["volume"])
        self.aN = attack_samples(self.atk_idx); self.astep = 1.0 / float(self.aN)
        self.ai = 0; self.ad = 0.0
        self.rN = release_samples(norm_to_index(env["release"])); self.ri = 0
        self.rd = 1.0; self.rstep = 1.0 / float(self.rN)
        if not full:
            if self.atk_idx == 0:
                self.start = False; self.st = self.HOLD
            else:
                self.closecnt = CLOSE; self.close = True

    # --- one output frame
    def _enter_close(self):
        if self.st == self.RELEASE: self.g = f32(self.g) * self.c0
        self.st = self.CLOSING; self.dstep = self.g * INV_CLOSE

    def frame(self, x):
        """x = (L, R) voice frame -> output frame. Transitions are taken before the frame, as c9068 does."""
        while True:
            if self.st == self.CLOSING and self.close:        # c9068 case 4 clears +0x115 on entry
                self.close = False
            if self.cnt == 0:
                if self.close and self.st != self.CLOSING:
                    self._enter_close(); self.close = False; continue
                if self.relpend and self.st in (self.ATTACK, self.HOLD):
                    self.relpend = False; self.st = self.RELEASE; continue
                if self.start and self.st == self.IDLE:
                    self.start = False; self.st = self.ATTACK
                    self.ad = 0.0; self.ai = 0; self.g = 0.0; self.c0 = 0.0; self.rd = 1.0
                    continue
            if self.st == self.ATTACK and self.ai + 1 > self.aN - 1:      # attack finished (no frame consumed)
                self.ai = 0; self.st = self.HOLD; self.g = 1.0; self.c0 = 1.0; continue
            if self.st == self.RELEASE and self.ri + 1 > self.rN - 1:
                self.ri = 0; self.st = self.IDLE; self.g = 0.0; continue
            break
        if self.cnt > 0 and (self.close or self.relpend or self.start): self.cnt -= 1
        v = f32(self.vol); st = self.st
        if st == self.IDLE:
            return (0.0, 0.0)
        if st == self.ATTACK:
            self.ai += 1; self.ad = self.ad + self.astep; d = f32(self.ad); self.g = d; self.c0 = d
            return tuple(f32(f32(c * d) * v) for c in x)
        if st == self.HOLD:
            return tuple(f32(c * v) for c in x)
        if st == self.RELEASE:
            self.ri += 1; self.rd = self.rd - self.rstep; d = f32(self.rd); self.g = d
            return tuple(f32(f32(f32(c * d) * f32(self.c0)) * v) for c in x)
        # CLOSING
        self.closecnt -= 1; self.g = f32(f32(self.g) - self.dstep); g = self.g
        out = tuple(f32(f32(c * g) * v) for c in x)
        if self.closecnt <= 0:
            self.st = self.IDLE; self.rd = 1.0
        return out


# ------------------------------------------------------------------------------------------------ PlayerUnit (one voice)
class Player:
    def __init__(self, env, start=0, n=N_BLOCK):
        self.env = env; self.start = start; self.n = n
        self.amp = Amp()
        self.playing = False; self.frame_pos = 0      # next frame index of the sounding voice
        self.iclose = -1                              # PlayerUnit +0x154 (voice) == +0x18c (Amplifier) for FULL triggers
        self.amp_at = -1; self.amp_full = 1           # +0x18c / +0x1a0 for the Amplifier retrigger
        self.latch = None
        self.written = True                           # False when the idle early return skipped the output copy
        self.early_return = True                      # False only to test the round-1 model (alternative explanation)

    def dispatch(self, offset, typ):                 # PPM s3: one latch, overwritten
        self.latch = (offset, typ)

    def _apply(self):                                # PPM 0x15f5cc on the domain above (F043)
        if self.latch is None: return
        o, t = self.latch; self.latch = None
        o = o if 0 <= o < self.n else 0               # procs clamp the offset to 0 <= o < block size
        if t == 0:
            self.amp.release_at(o); return
        if t & 4:                                     # 15, 12: voice start + amp trigger (off, 1)
            ic = self.amp.close_at(o)
            self.iclose = ic; self.amp_at = ic; self.amp_full = 1
            return
        if (t & 1) and self.env.get("bRetriggerMode"):   # 11, 9: envelope-only amp trigger (off, 0)
            self.amp_at = o; self.amp_full = 0

    def _voice(self, k):
        if not self.playing: return (0.0, 0.0)
        self.frame_pos += 1
        j = self.frame_pos
        return (src_sample(j, 0), src_sample(j, 1))

    def render(self):
        self._apply()
        n = self.n; out = []
        if self.early_return and not self.playing and self.iclose == -1:     # 0x167d08..0x167ea4: idle early return
            self.amp_at = -1                           # +0x188 already cleared; +0x18c is overwritten by the next FULL
            self.written = False
            return [(0.0, 0.0)] * n
        self.written = True
        ic = self.iclose if (self.iclose != -1 and self.iclose < n) else None
        aa = self.amp_at if (self.amp_at != -1 and self.amp_at < n) else None
        for k in range(n):
            if ic is not None and k == ic:
                self.playing = True; self.frame_pos = self.start      # first frame out = start + 1
            if aa is not None and k == aa:
                self.amp.trigger(self.env, self.amp_full)
            out.append(self.amp.frame(self._voice(k)))
        if ic is not None: self.iclose = -1
        elif self.iclose != -1: self.iclose -= n
        if aa is not None: self.amp_at = -1
        elif self.amp_at != -1: self.amp_at -= n
        return out


def first_diff(a, b):
    for k, (x, y) in enumerate(zip(a, b)):
        if x != y: return k
    return None
