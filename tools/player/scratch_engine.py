"""Model of the 1.60 TimeStretchScratch engine (PlayerUnit stretch mode 0): pitch by resampling.

Own code, no firmware bytes: every constant is read at run time from your own copy of the 1.60 EP085_Main_R
(SHA-256 3d1392a6...5464) with load(app_path). Bit-exact (float32, per channel) against the real 1.60 render
0xe0d10 run in emulation, for a fresh voice at a constant pitch: see docs/sample-player/README.md and
research-notes/AE-sample-player/findings-ledger.md, A-F007 (check: verify/check_scratch.py).

Signal chain per output frame k (k = 0 is the voice's first frame):
  1. position: f = f32(f + ratio); n = floor(f); I += n; f = f32(f - n)          (float32 fractional accumulator)
  2. 2x half-band grid g: g(2j) = x[j] * 0.5, g(2j+1) = 23-tap half-band value between x[j] and x[j+1]
  3. 4-point cubic on g at grid 2I-1..2I+2 with t = 2f (f < 0.5), or on 2I..2I+3 with t = 2f - 1 (f >= 0.5)
  4. times G (2.0 for ratio >= 1; less below 1), then two first-order sections (identity-like for ratio >= 1,
     a low-pass for ratio < 1), plus a third high-pass-like section when ratio < 0.5.
Scope: one voice from its start, constant ratio, forward play. Not modelled: reverse, ratio changes during a voice,
loop wrap, sample end, the window refill path at the sample's edges (zero outside the sample is assumed).
"""
import math, struct

import numpy as np
F = np.float32
SHA = "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464"

# 1.60 addresses of the constants (code literal pools); values are read from your file.
A_HALFBAND = 0xe0880       # 11 float pairs (L, R identical), step 8
A_LO_KNEE, A_LO_GAIN = 0xe10f4, 0xe10f8
A_HP_A, A_HP_B = 0xe054c, 0xe0550
A_SEMI, A_CENT = 0x84a2d8, 0x84a3a0   # pitch tables (A-F003)


class Consts:
    pass


def load(app_path):
    """Read the model's constants from your own 1.60 application (ELF, image base 0x8000)."""
    import hashlib
    data = open(app_path, "rb").read()
    assert hashlib.sha256(data).hexdigest() == SHA, "not the 1.60 EP085_Main_R"
    # minimal ELF32 program-header walk to map VA -> file offset
    phoff, = struct.unpack_from("<I", data, 0x1c); phent, phnum = struct.unpack_from("<HH", data, 0x2a)
    segs = []
    for i in range(phnum):
        p_type, p_off, p_va, _, p_fsz = struct.unpack_from("<IIIII", data, phoff + i * phent)
        if p_type == 1: segs.append((p_va, p_fsz, p_off))
    def f32(va):
        for v, sz, o in segs:
            if v <= va < v + sz: return F(struct.unpack_from("<f", data, o + va - v)[0])
        raise KeyError(hex(va))
    c = Consts()
    c.hb = [f32(A_HALFBAND + 8 * i) for i in range(11)]
    c.lo_knee, c.lo_gain = f32(A_LO_KNEE), f32(A_LO_GAIN)
    c.hp_a, c.hp_b = f32(A_HP_A), f32(A_HP_B)
    c.semi = [f32(A_SEMI + 4 * i) for i in range(49)]
    c.cent = [f32(A_CENT + 4 * i) for i in range(100)]
    c.sixth = F(1.0) / F(6.0)              # 0x3e2aaaab, built by the static initialiser 0x12cd0
    c.flush = F(1.1338e-05)                 # .bss 0xb82468, also from 0x12cd0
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


def _cubic(c, t, y0, y1, y2, y3):
    t = F(t); t2 = F(t * t); t3 = F(t2 * t); two = F(2.0)
    a = F(y3 * F(t3 - t)); b = F(y0 * F(t3 + F(two * t)))
    p = F(F(a - b) * c.sixth)
    q1 = F(y1 * F(F(F(t3 - t) - F(two * t2)) + two))
    q2 = F(y2 * F(F(t3 - t2) - F(two * t)))
    q = F(F(q1 - q2) + F(y0 * t2))
    return F(p + F(q * F(0.5)))


def _section(c, xv, st, cf):
    b, cc, d = cf
    s = st[0]; v = F(xv - F(b * s)); o = F(F(cc * v) + F(d * s))
    if abs(s) > 2.0 and abs(v) > 2.0: v = F(v * c.flush)
    st[0] = F(max(min(v, F(2.0)), F(-2.0)))
    return o


def render(c, x, ratio, nframes, f0=0.0):
    """x: callable j -> float32 sample of one channel (0 outside the sample). Returns nframes float32 outputs.
    f0: fractional read position carried over from the track's previous voice (A-F015); 0.0 for a fresh track."""
    r = F(ratio); a = F(abs(r)); one = F(1.0)
    if a < one:
        r2 = F(a * a)
        T = F(F(r2 * c.lo_gain) * F(one - F(a + a))) if a < c.lo_knee else F(a * F(r2 + F(F(one - a) * F(3.0))))
    else:
        T = one
    g = F(T + F(F(T - F(F(2.0) * F(0.5))) * F(0.0625)))       # one smoothing step from the initial 2.0
    g = one if g > 1.0 else (F(0.0) if g < 0.0 else g)
    G = F(g + g)
    if a < one:
        b0 = F(F(a + a) - one); cf = (b0, F(F(b0 + one) * F(0.5)), F(F(b0 + one) * F(0.5)))
    else:
        cf = (one, one, one)
    hp = a < F(0.5)
    if hp:
        b3 = F(-F(c.hp_a + F(a * c.hp_b))); c3 = F(F(one - b3) * F(0.5)); cf3 = (b3, c3, F(-c3))
    def hb(j):
        acc = F(0)
        for i in range(11): acc = F(acc + F(c.hb[i] * F(F(x(j - 10 + i)) + F(x(j + 11 - i)))))
        return acc
    g2 = lambda m: F(F(x(m // 2)) * F(0.5)) if m % 2 == 0 else hb(m // 2)
    f = F(f0); I = 0; s1 = [F(0)]; s2 = [F(0)]; s3 = [F(0)]; out = []
    for _ in range(nframes):
        f = F(f + r); n = math.floor(f); I += n; f = F(f - F(n))
        if f < 0.5: t = F(float(f) * 2.0); s0 = 2 * I - 1
        else: t = F((float(f) - 0.5) * 2.0); s0 = 2 * I
        y = _cubic(c, t, *(g2(s0 + i) for i in range(4)))
        o = _section(c, _section(c, F(y * G), s1, cf), s2, cf)
        if hp: o = _section(c, o, s3, cf3)
        out.append(o)
    return out
