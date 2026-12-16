"""Persistent model of the 1.60 TimeStretchScratch engine: OFF (mode 0) and RESMPL (mode 1), reverse included.

Own code, no firmware bytes: every constant is read at run time from your own copy of the 1.60 EP085_Main_R
(SHA-256 3d1392a6...5464) with load(app_path). Ported from the worker/critic loop's reviewed models (A-H000 part 2 and
A-H003); see docs/sample-player/README.md and research-notes/AE-sample-player/findings-ledger.md: A-F007, A-F008,
A-F015, A-F016, A-F018 (persistent object, ratio-1 snap), A-F020 (RESMPL speed law), A-F021 (RESMPL output, reverse).
Check: verify/check_resmpl.py.

What this adds to scratch_engine.py (which stays as the simpler fresh-voice model):
  - NEON flush-to-zero on every vector-unit result (denormals become signed zero), as the 1.60 code does;
  - one Engine object per track that keeps the read fraction f (+0x50), the gain G (+0x80), the last ratio (+0x4c) and
    the three section states across voices; a new voice only resets the integer read position (A-F018);
  - the ratio-1 snap in the position routine 0xde7bc: at |ratio - 1| <= 2^-23 a carried fraction f != 1 decays by
    f <- f - (f - 1) * 0.0625 per frame while f > 1.0001, else f = 1 (A-F018). The test uses the SIGNED ratio
    (0xde900), so a reverse voice at ratio -1 is never snapped (A-F035);
  - reverse (negative ratio): the position decrements per carry, the render uses |ratio|, and the cubic is evaluated
    on the mirrored grid points (A-F021);
  - speed_mode1(): the RESMPL per-block speed f32(tempo / sample BPM), 1.0 when the BPM is 0, clamped 0.25...4.0 (A-F020).
Scope (as reviewed): the emulation rig's trigger path, constant ratio within each engine call (RESMPL: one speed per
64-frame block), reverse not reaching the sample start or a loop, output before the Amplifier. Not modelled: loop
wrap, the sample edges' window refill, pitch changes inside an engine call other than per block.
"""
import math, struct

import numpy as np

F = np.float32
SHA = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"
ONE, HALF, TWO = F(1.0), F(0.5), F(2.0)
TINY = F(1.17549435e-38)

# 1.60 addresses of the constants (code literal pools); values are read from your file.
A_HALFBAND = 0xe0880                    # 11 float pairs (L, R identical), step 8
A_KNEE, A_GAIN, A_K16 = 0xe10f4, 0xe10f8, 0xe10fc
A_HP_A, A_HP_B = 0xe054c, 0xe0550
A_SEMI, A_CENT = 0x84a2d8, 0x84a3a0
A_EPS_RENDER = 0xe10e8                  # f32 1.1920929e-07: coefficient recompute threshold (0xe1104)
A_EPS_POS, A_SNAP_HI, A_SNAP_K = 0xdeaf0, 0xdeaf8, 0xdeb08   # ratio-1 snap constants in 0xde7bc (f64, f64, f32)


class Consts:
    pass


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
    c = Consts()
    c.hb = [f32(A_HALFBAND + 8 * i) for i in range(11)]
    c.knee, c.gain, c.k16 = f32(A_KNEE), f32(A_GAIN), f32(A_K16)
    c.hp_a, c.hp_b = f32(A_HP_A), f32(A_HP_B)
    c.semi = [f32(A_SEMI + 4 * i) for i in range(49)]
    c.cent = [f32(A_CENT + 4 * i) for i in range(100)]
    c.eps = f32(A_EPS_RENDER)
    c.eps_pos, c.snap_hi, c.snap_k = f64(A_EPS_POS), f64(A_SNAP_HI), f32(A_SNAP_K)
    c.sixth = F(1.0) / F(6.0)           # 0x3e2aaaab, built at run time by the static initialiser 0x12cd0
    return c


def ratio_mode0(c, cents):
    """TIME STRETCH OFF pitch ratio (A-F003): clamp to +-2400 cents, SEMI x CENT with floor division."""
    cents = max(-2400, min(2400, int(cents)))
    return F(c.semi[cents // 100 + 24] * c.cent[cents % 100])


def speed_mode1(tempo, bpm, lo=F(0.25), hi=F(4.0), inverted=False):
    """RESMPL per-block speed (A-F020): f32(tempo / bpm) in double precision, 1.0 when bpm == 0, clamped [lo, hi].
    `inverted` is a deliberately wrong alternative (bpm / tempo) for the check."""
    if float(bpm) == 0.0: s = F(1.0)
    elif inverted: s = F(float(bpm) / float(tempo))
    else: s = F(float(tempo) / float(bpm))
    if s > hi: s = F(hi)
    elif s < lo: s = F(lo)
    return s


def z(x):
    """One NEON float32 result: a denormal becomes signed zero (flush-to-zero)."""
    x = F(x)
    if x != 0 and abs(x) < TINY: return F(-0.0) if np.signbit(x) else F(0.0)
    return x


def cubic(c, t, y0, y1, y2, y3):
    t = F(t); t2 = z(t * t); t3 = z(t2 * t)
    a = z(y3 * z(t3 - t)); b = z(y0 * z(t3 + z(TWO * t)))
    p = z(z(a - b) * c.sixth)
    q1 = z(y1 * z(z(z(t3 - t) - z(TWO * t2)) + TWO))
    q2 = z(y2 * z(z(t3 - t2) - z(TWO * t)))
    q = z(z(q1 - q2) + z(y0 * t2))
    return z(p + z(q * HALF))


def _section_coef(r):
    if F(0) <= r < ONE:
        b = F(F(r + r) - ONE); cc = F(F(b + ONE) * HALF); return (b, cc, cc)
    return (ONE, ONE, ONE)


class Engine:
    """One TimeStretchScratch object (one per track). Call new_voice() at each trigger, then render_call() per engine
    call. `no_snap=True` removes the ratio-1 snap and `abs_snap=True` tests |ratio| instead of the signed ratio
    (deliberately wrong alternatives for the check)."""

    def __init__(self, c, no_snap=False, abs_snap=False):
        self.c = c; self.no_snap = no_snap; self.abs_snap = abs_snap
        self.f = F(0.0); self.I = 0; self.coefr = F(1.0); self.G = F(2.0)
        self.st = {ch: [F(0), F(0), F(0)] for ch in (0, 1)}
        self.cf = [(ONE, ONE, ONE), (ONE, ONE, ONE), (F(-1), ONE, F(-1))]
        self.rev = False

    def new_voice(self, start=0):
        """A trigger resets only the integer read position (start = sample end for reverse); f, G, the last ratio
        and the section states carry over from the track's previous voice (A-F015, A-F018)."""
        self.I = start

    def _step_pos(self, a, rs):                      # 0xde7bc, |ratio| = a, signed ratio = rs
        c = self.c
        f = F(self.f + a)
        snap_r = a if self.abs_snap else rs          # 0xde900 reloads the signed rate (A-F035)
        if not self.no_snap and abs(float(snap_r) - 1.0) <= c.eps_pos and abs(float(f) - 1.0) > c.eps_pos:
            f = F(f - F(F(f - ONE) * c.snap_k)) if float(f) > c.snap_hi else ONE
        n = 0
        while f >= ONE:
            f = F(f - ONE); n += 1
        self.I += -n if self.rev else n
        self.f = f

    def _recompute(self, r):                         # 0xe1104
        c = self.c
        if r < ONE:
            r2 = F(r * r)
            T = F(F(r2 * c.gain) * F(ONE - F(r + r))) if r < c.knee else F(r * F(r2 + F(F(ONE - r) * F(3.0))))
        else:
            T = ONE
        g = F(T + F(F(T - F(self.G * HALF)) * c.k16))
        g = ONE if g > ONE else (F(0.0) if g < 0 else g)
        self.G = F(g + g)
        self.cf[0] = self.cf[1] = _section_coef(r)
        if r < HALF:
            b = F(-F(c.hp_a + F(r * c.hp_b))); cc = F(F(ONE - b) * HALF); self.cf[2] = (b, cc, F(-cc))
        self.coefr = r

    def _section(self, x, ch, k):
        b, cc, d = self.cf[k]; s = self.st[ch][k]
        v = z(x - z(b * s)); out = z(z(cc * v) + z(d * s))
        # 0xe0f68 multiplies v by a .bss constant when |s| > 2 and |v| > 2; s is clamped to +-2, so that never runs
        assert not (abs(s) > TWO and abs(v) > TWO), "unreachable flush path reached"
        self.st[ch][k] = F(max(min(v, TWO), F(-2.0)))
        return out

    def _hb(self, x, j):
        acc = F(0)
        for i in range(11): acc = z(acc + z(self.c.hb[i] * z(x(j - 10 + i) + x(j + 11 - i))))
        return acc

    def _grid(self, x, m):
        return z(x(m // 2) * HALF) if m % 2 == 0 else self._hb(x, m // 2)

    def _interp(self, x):
        f = self.f; I = self.I
        if not self.rev:
            if f < HALF: t = F(float(f) * 2.0); s0 = 2 * I - 1
            else: t = F((float(f) - 0.5) * 2.0); s0 = 2 * I
        else:                                        # 0xe1064 / 0xe1300: mirrored phase on the same grid points
            if f > HALF: t = F((1.0 - float(f)) * 2.0); s0 = 2 * I - 1
            else: t = F((0.5 - float(f)) * 2.0); s0 = 2 * I
        return cubic(self.c, t, *(self._grid(x, s0 + i) for i in range(4)))

    def render_call(self, xs, ratio, n):
        """One engine call of n frames at a constant ratio (negative = reverse). xs = (x_L, x_R): callables j -> sample
        (0.0 outside the sample). Returns (L, R) lists of float32, the engine output before the Amplifier."""
        self.rev = float(ratio) < 0
        r = F(abs(ratio)); rs = F(ratio)
        L, R = [], []
        for _ in range(n):
            self._step_pos(r, rs)
            if abs(F(self.coefr - r)) > self.c.eps: self._recompute(r)
            hp = r < HALF
            for ch, x in ((0, xs[0]), (1, xs[1])):
                y = self._interp(x)
                g = self.G if self.I >= 0 else F(0)
                v = self._section(self._section(z(y * g), ch, 0), ch, 1)
                if hp: v = self._section(v, ch, 2)
                (L if ch == 0 else R).append(v)
        return L, R
