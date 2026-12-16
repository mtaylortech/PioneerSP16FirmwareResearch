"""Model of the 1.60 TimeStretchScratch engine (PlayerUnit stretch mode 0; also the mode-1 path, A-F021) as ONE
persistent per-track object, plus the PlayerUnit pitch-request law that drives it.

Own code (MIT, see LICENSE at the repository root), no firmware bytes: every constant is read at run time from your own copy of the 1.60 EP085_Main_R
(SHA-256 3d1392a6...5464) with load(app_path), including the two constants the static initialiser 0x12cd0 builds
from movw/movt immediates (cubic 1/6 at .bss 0xb82458, section flush factor at .bss 0xb82468).

Engine (object of 0xa8 bytes, ctor 0xe0554); fields kept here, by offset of the real object:
  +0x40 target rate, +0x44 current rate, +0x60 last target, +0x64 glide step   (rate setter 0xde328 / slot 11 0xe02d0;
        per-call rate table 0xde63c: with flag 1 the setter writes +0x40 = +0x44 = +0x60, so the table is constant)
  +0x50 read fraction f (0xde7bc)        +0x4c ratio of the current coefficients    +0x80 smoothed gain G (both lanes)
  +0x70/+0x74/+0x78 section objects: state lane pair at +0x30, coefficients b/c/d at +0x18/+0x20/+0x28
The integer read position I is the PlayerUnit's (passed to 0xde7bc as r1); a new voice sets it to the voice start.
Per frame (0xde7bc then 0xe0d10):
  1. f = f32(f + |r|); ratio-1 snap when |r_signed - 1| <= 2^-23 and |f - 1| > 2^-23: f > 1.0001 -> f - (f-1)*0.0625,
     else 1.0; then while f >= 1: f -= 1, I += 1 (forward) or I -= 1 (reverse, rate < 0)          (A-F008, A-F018)
  2. recompute gain / section coefficients when |+0x4c - |r|| > 2^-23 (0xe1104)                       (A-F007)
  3. 2x half-band grid + 4-point cubic (forward t = 2f / 2f-1; reverse t = 2(1-f) / 2(0.5-f))         (A-F007, A-F021)
  4. x G (0 when I < 0), two first-order sections, a third when |r| < 0.5; NEON flush-to-zero throughout.
PlayerUnit side (Track): stretch setter 0x165210 -- parked while a voice sounds, then applied at the next voice start
or dropped at the next block if the mode is unchanged; ignored when idle unless the mode changes; rate pushed at every
voice start and every block; a switch back from the FGPR (mode 2) zeroes the sections; set-source zeroes the sections
and restarts the read position (call Track.set_source()).
Evidence: A-F005-A-F008, A-F015-A-F018, A-F021 and A-H016 (check: verify/check_scratch.py --only sequence).
Scope: rig stand-ins (reader, voice data, tempo), mode-2 voices not modelled (the Scratch tables keep running during
them), loop wrap not modelled; zero outside the sample is the reader stand-in's value past the end (1.60 reads on).
"""
import math, struct

import numpy as np
F = np.float32
SHA = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"

# 1.60 addresses of the constants (code literal pools and movw/movt pairs); values are read from your file.
A_HALFBAND = 0xe0880                 # 11 float pairs (L, R identical), step 8
A_LO_KNEE, A_LO_GAIN, A_K16 = 0xe10f4, 0xe10f8, 0xe10fc
A_EPS_R = 0xe10e8                    # recompute threshold (float)
A_HP_A, A_HP_B = 0xe054c, 0xe0550
A_SEMI, A_CENT = 0x84a2d8, 0x84a3a0  # pitch tables (A-F003)
A_SNAP_EPS, A_SNAP_HI, A_SNAP_K = 0xdeaf0, 0xdeaf8, 0xdeb08   # 0xde7bc: 2^-23 (double), 1.0001 (double), 0.0625
A_GLIDE = (0xde7ac, 0xde7b0, 0xde7b4, 0xde7b8)                  # 0xde63c: eps, 1/512, -2^-15, +2^-15
A_SIXTH = (0x12ce8, 0x12cec)         # movw/movt r6 in 0x12cd0 -> .bss 0xb82458
A_FLUSH = (0x12d88, 0x12da4)         # movw/movt ip in 0x12cd0 -> .bss 0xb82468
RATE_CLAMP = 8.0                     # 0xde328 (vmov.f32 #8.0 immediate)

ONE, HALF, TWO = F(1.0), F(0.5), F(2.0)
TINY = F(1.17549435e-38)


class Consts:
    pass


def _movw_movt(w_lo, w_hi):
    def imm(w): return ((w >> 4) & 0xf000) | (w & 0xfff)
    assert (w_lo & 0x0ff00000) == 0x03000000 and (w_hi & 0x0ff00000) == 0x03400000, "not a movw/movt pair"
    return F(struct.unpack("<f", struct.pack("<I", (imm(w_hi) << 16) | imm(w_lo)))[0])


def load(app_path):
    """Read the model's constants from your own 1.60 application (ELF, image base 0x8000)."""
    import hashlib
    data = open(app_path, "rb").read()
    assert hashlib.sha256(data).hexdigest() == SHA, "not the 1.60 EP085_Main_R"
    phoff, = struct.unpack_from("<I", data, 0x1c); phent, phnum = struct.unpack_from("<HH", data, 0x2a)
    segs = []
    for i in range(phnum):
        p_type, p_off, p_va, _, p_fsz = struct.unpack_from("<IIIII", data, phoff + i * phent)
        if p_type == 1: segs.append((p_va, p_fsz, p_off))
    def off(va):
        for v, sz, o in segs:
            if v <= va < v + sz: return o + va - v
        raise KeyError(hex(va))
    def f32(va): return F(struct.unpack_from("<f", data, off(va))[0])
    def f64(va): return struct.unpack_from("<d", data, off(va))[0]
    def u32(va): return struct.unpack_from("<I", data, off(va))[0]
    c = Consts()
    c.hb = [f32(A_HALFBAND + 8 * i) for i in range(11)]
    c.knee, c.gain, c.k16 = f32(A_LO_KNEE), f32(A_LO_GAIN), f32(A_K16)
    c.eps_r = f32(A_EPS_R)
    c.hp_a, c.hp_b = f32(A_HP_A), f32(A_HP_B)
    c.semi = [f32(A_SEMI + 4 * i) for i in range(49)]
    c.cent = [f32(A_CENT + 4 * i) for i in range(100)]
    c.snap_eps, c.snap_hi, c.snap_k = f64(A_SNAP_EPS), f64(A_SNAP_HI), f32(A_SNAP_K)
    c.g_eps, c.g_div, c.g_min_neg, c.g_min_pos = (f32(a) for a in A_GLIDE)
    c.sixth = _movw_movt(u32(A_SIXTH[0]), u32(A_SIXTH[1]))
    c.flush = _movw_movt(u32(A_FLUSH[0]), u32(A_FLUSH[1]))
    c.ftz = True                      # NEON (Advanced SIMD) always flushes denormals on ARMv7 (A-F007)
    return c


def pitch_ratio(c, mode, cents):
    """A-F002/A-F003: cents after the mode's range law, and the float32 ratio (None if the index leaves the table)."""
    if mode == 0: cents = max(-2400, min(2400, cents))
    else:
        if cents > 1200: cents -= 1200
        elif cents < -1200: cents += 1200
        if mode == 2: cents = max(-1200, min(1200, cents))
    i = cents // 100 + 24
    return cents, (F(c.semi[i] * c.cent[cents % 100]) if 0 <= i < 49 else None)


class Engine:
    """One TimeStretchScratch object (lives as long as the track's PlayerUnit). Construct = ctor 0xe0554 state."""
    def __init__(self, c):
        self.c = c
        self.f = F(0.0)               # +0x50
        self.coefr = ONE              # +0x4c
        self.G = TWO                  # +0x80 (ctor: one smoothing step from 0 at ratio 1 -> 2.0)
        self.target = self.cur = self.last_target = ONE     # +0x40 / +0x44 / +0x60
        self.step = F(0.0)            # +0x64
        self.st = [[F(0)] * 3 for _ in (0, 1)]              # section states (+0x30 lane pair of +0x70/+0x74/+0x78)
        self.cf = [(ONE, ONE, ONE), (ONE, ONE, ONE), (F(-1), ONE, F(-1))]

    # ---- NEON op result (flush-to-zero) ----
    def z(self, x):
        x = F(x)
        if self.c.ftz and x != 0 and abs(x) < TINY: return F(-0.0) if np.signbit(x) else F(0.0)
        return x

    # ---- 0xde328 + slot 11 0xe02d0: rate setter (flag 1 from the PlayerUnit push 0x167ff8 -> 0xdf098) ----
    def set_rate(self, v, flag=1):
        v = F(v)
        if v > RATE_CLAMP: v = F(RATE_CLAMP)
        elif v < -RATE_CLAMP: v = F(-RATE_CLAMP)
        if flag: self.last_target = v
        self.target = v
        if flag: self.cur = v

    # ---- slot 2 0xe02e4: section reset (manager 0xdef00 set-source, 0xdf20c engine switch) ----
    def reset_sections(self):
        self.st = [[F(0)] * 3 for _ in (0, 1)]

    # ---- 0xde63c: per-call rate table ----
    def rate_table(self, n):
        c = self.c; T = self.target; cur = self.cur; s10 = self.last_target
        if abs(F(T - cur)) <= c.g_eps:
            self.cur = T
            return [T] * n
        out = []
        for _ in range(n):
            if abs(F(T - s10)) <= c.g_eps: stp = self.step
            else:
                stp = F(F(T - cur) * c.g_div)
                if stp > 0:
                    if stp < c.g_min_pos: stp = c.g_min_pos
                elif not stp <= c.g_min_neg:
                    if stp < 0: stp = c.g_min_neg
                s10 = T; self.step = stp
            cur = F(stp + cur)
            d = F(T - cur)
            if abs(d) <= c.g_eps or F(d * self.step) > 0:      # 0xde6bc / 0xde6d0: keep gliding
                out.append(cur); continue
            cur = T; self.step = F(0.0)
            out += [T] * (n - len(out))
            break
        self.cur = cur; self.last_target = s10
        return out

    # ---- 0xe1104: gain and section coefficients for |r| ----
    def recompute(self, r):
        c = self.c
        if r < ONE:
            r2 = F(r * r)
            if r < c.knee: T = F(F(r2 * c.gain) * F(ONE - F(r + r)))
            else: T = F(r * F(r2 + F(F(ONE - r) * F(3.0))))
        else:
            T = ONE
        g = F(T + F(F(T - F(self.G * HALF)) * c.k16))
        g = ONE if g > ONE else (F(0.0) if g < 0 else g)
        self.G = F(g + g)
        if F(0) <= r < ONE:
            b = F(F(r + r) - ONE); cc = F(F(b + ONE) * HALF); self.cf[0] = self.cf[1] = (b, cc, cc)
        else:
            self.cf[0] = self.cf[1] = (ONE, ONE, ONE)
        if r < HALF:
            b = F(-F(c.hp_a + F(r * c.hp_b))); cc = F(F(ONE - b) * HALF); self.cf[2] = (b, cc, F(-cc))
        self.coefr = r

    def _section(self, x, ch, k):
        z = self.z; b, cc, d = self.cf[k]; s = self.st[ch][k]
        v = z(x - z(b * s)); out = z(z(cc * v) + z(d * s))
        if abs(s) > TWO and abs(v) > TWO: v = z(v * self.c.flush)
        self.st[ch][k] = F(max(min(v, TWO), F(-2.0)))
        return out

    def _cubic(self, t, y0, y1, y2, y3):
        z = self.z; c = self.c
        t = F(t); t2 = z(t * t); t3 = z(t2 * t)
        a = z(y3 * z(t3 - t)); b = z(y0 * z(t3 + z(TWO * t)))
        p = z(z(a - b) * c.sixth)
        q1 = z(y1 * z(z(z(t3 - t) - z(TWO * t2)) + TWO))
        q2 = z(y2 * z(z(t3 - t2) - z(TWO * t)))
        q = z(z(q1 - q2) + z(y0 * t2))
        return z(p + z(q * HALF))

    def _grid(self, x, m):
        z = self.z
        if m % 2 == 0: return z(x(m // 2) * HALF)
        j = m // 2; acc = F(0)
        for i in range(11): acc = z(acc + z(self.c.hb[i] * z(x(j - 10 + i) + x(j + 11 - i))))
        return acc

    def render(self, xs, I, n):
        """One engine call: 0xde7bc (rate table, positions) then 0xe0d10. xs = (x_L, x_R), callables j -> float32
        (the sample as the engine's window delivers it). I = PlayerUnit read position at the call start.
        Returns (L, R, I at the end)."""
        c = self.c
        rates = self.rate_table(n)
        rev = self.cur < 0
        L, R = [], []
        for k in range(n):
            rs = rates[k]; r = F(abs(rs))
            f = F(self.f + r)
            if abs(float(rs) - 1.0) <= c.snap_eps and abs(float(f) - 1.0) > c.snap_eps:   # signed table value (0xde900)
                f = F(f - F(F(f - ONE) * c.snap_k)) if float(f) > c.snap_hi else ONE
            while f >= ONE:
                f = F(f - ONE); I += -1 if rev else 1
            self.f = f
            if abs(F(self.coefr - r)) > c.eps_r: self.recompute(r)
            if not rev:
                if f < HALF: t = F(float(f) * 2.0); s0 = 2 * I - 1
                else: t = F((float(f) - 0.5) * 2.0); s0 = 2 * I
            else:
                if f > HALF: t = F((1.0 - float(f)) * 2.0); s0 = 2 * I - 1
                else: t = F((0.5 - float(f)) * 2.0); s0 = 2 * I
            g = self.G if I >= 0 else F(0)
            for ch in (0, 1):
                x = xs[ch]
                y = self._cubic(t, *(self._grid(x, s0 + i) for i in range(4)))
                v = self._section(self._section(self.z(y * g), ch, 0), ch, 1)
                if r < HALF: v = self._section(v, ch, 2)
                (L if ch == 0 else R).append(v)
        return L, R, I


class Track:
    """The PlayerUnit side that drives one Engine: stretch setter 0x165210 (direct path), voice start (0x166dc4 ->
    0x166ed0), per-block render 0x167350, engine selection (manager 0xdf20c). Modes: 0 (pitch by resampling: rate =
    +-ratio), 1 (rate = +-speed, speed = clamp(tempo/BPM, 0.25, 4) computed per block, A-F020/A-F021; pass it as
    `speed`), 2 (the FGPR renders, the Scratch object is not called)."""
    def __init__(self, c, speed=1.0):
        self.c = c; self.e = Engine(c)
        self.mode = 3; self.cents = 0; self.ratio = ONE       # PU +0xb8 (ctor 3) / +0xc0 (=+0xc4, +0xd0 = 0) / +0xc8
        self.speed = F(speed)                                  # PU +0xcc in mode 1
        self.rev = False                                       # PU +0x96
        self.sounding = False                                  # PU +0x94
        self.parked = None                                     # PU +0x1e0: (+0x1e4 mode, +0x1e8 cents)
        self.sel = 0                                           # manager +0x18: 0 Scratch, 1 FGPR
        self.I = 0

    def _rate(self):
        v = self.speed if self.mode == 1 else self.ratio
        return F(-v) if self.rev else v

    def _mode_apply(self, mode, cents):
        """0x164ca4 with a mode change: +0xb8 = mode, +0xc0 = cents after the mode's range law, +0xc8 ratio."""
        self.mode = mode; self.cents, self.ratio = pitch_ratio(self.c, mode, cents)

    def push(self, flag=1):
        """0x167ff8 -> 0xdf098 -> 0xde328 (flag 1) -> slot 11: +0x40 = +0x44 = +0x60 = rate (modes 0 and 1)."""
        if self.mode in (0, 1): self.e.set_rate(self._rate(), flag)

    def setter(self, mode, cents):
        """0x165210 direct path (PU+0xf8 task box idle; source set, +0xf4 != 0). Voice sounding (+0x94): parked
        (0x165304-0x165320). Idle: 0x164ca4 applies the cents only on a mode change (ctor +0xb8 = 3, so the first call
        does); a same-mode call returns at 0x164cc4 and 0x16534c recomputes +0xc4/+0xc8 from the unchanged +0xc0
        (+0xd0 = 0 here): the cents argument is ignored; the rate is pushed again (0x1653bc -> 0x167ff8)."""
        if self.sounding: self.parked = (mode, cents); return
        if self.mode != mode: self._mode_apply(mode, cents)
        self.push()

    def block(self):
        """0x167350, each block of a sounding voice: a parked request goes to 0x164ca4 (0x167560) and +0x1e0 is cleared
        (0x16756c). Same mode: 0x164ca4 returns at 0x164cc4, the request is dropped. Then the rate push (0x167454)."""
        if not self.sounding: return
        if self.parked is not None:
            mode, cents = self.parked; self.parked = None
            if mode != self.mode: self._mode_apply(mode, cents)
        self.push()

    def new_voice(self, start, rev=False):
        """Voice start (0x166dc4 -> 0x166ed0): reverse flag from the voice data (PPM -> 0x165a2c writes +0x96/+0x16c
        only); a parked request is applied (0x16700c forces +0xb8 = 3 so 0x164ca4 runs, 0x167020); the rate is pushed
        with the new sign (0x166f1c -> 0x167ff8). I = voice start. The engine state is not touched."""
        self.rev = rev
        if self.parked is not None:
            mode, cents = self.parked; self.parked = None; self._mode_apply(mode, cents)
        self.push()
        self.I = start; self.sounding = True
        if self.mode == 2: self.sel = 1

    def set_source(self, start):
        """PlayerUnit set-source 0x163570 -> manager 0xdef00 -> Scratch slot 2 0xe02e4: sections zeroed; the PlayerUnit
        read position goes back to the voice start (f, G, +0x4c and the rate carry)."""
        self.e.reset_sections(); self.I = start

    def render(self, xs, n):
        """One Scratch engine call of n frames. When the manager switches back from the FGPR (0xdf20c, selector change)
        it calls the Scratch slot 2 0xe02e4 first: section states zeroed."""
        if self.sel != 0: self.e.reset_sections(); self.sel = 0
        L, R, self.I = self.e.render(xs, self.I, n)
        return L, R


def render(c, x, ratio, nframes, f0=0.0):
    """Fresh engine, one voice from position 0 at a constant ratio, one channel (kept for the A-F007 checks).
    x: callable j -> float32 sample (0 outside the sample); f0: read fraction carried in (A-F015)."""
    e = Engine(c); e.f = F(f0); e.set_rate(ratio)
    xx = lambda j: F(x(j))
    L, _, _ = e.render((xx, xx), 0, nframes)
    return L
