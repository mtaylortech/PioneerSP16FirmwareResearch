"""A-H004 part 2 (own code): pure-Python model of the 1.60 FGPR inner splice stretcher (object = *(FGPR+0x509e8)).
Literal translation of the 1.60 routines, operating on a memory image of the inner object (0x55e00 bytes) followed by
the heap blocks it points to (schedule table *(+0x55964), 0xfa0 bytes; 8 window tables), i.e. ONE contiguous region
[base, base + SIZE) exactly as laid out by the real constructor (bump allocator).  Offsets below are byte offsets from
the inner object (the disassembly's); Ghidra word index k <-> byte 4k.
Arithmetic: scalar VFP float32 = numpy float32 (IEEE, no flush); NEON (the crossfade vmul/vadd.f32 d-regs) flushes
denormals to zero; double = Python float; vcvt.s32.f32/f64 = truncate toward zero, saturating, NaN -> 0.
Routines: 0xd7740 (stretch), 0xce62c/0xce5c8 (biquad), 0xd34a0 (search scheduler), 0xd4998 (t<1 splice decision),
0xd2b58 (search step), 0xd0094 (one correlation lag), 0xcff54, 0xcfdbc (search setup), 0xd2a0c (onset scan),
0xcf9e8 (t>1 splice), 0xd7440 (level ratio), 0xd0f58, 0xcdc74.
Knobs (for alternative models / plants): KN dict."""
import struct
import numpy as np

F = np.float32
SIZE = 0x63fa0                     # inner object .. end of the last window table (0x500b5230 - 0x50051290 in the rig)
RING = 25000
DBL_MIN = 2.2250738585072014e-308
TINY = F(1.1754944e-38)
KN = dict(search_window_off=0, fixed_jump=False, fixed_idx=None, metric_ulp=0, normalised=False, acc_double=False)


def s32(v):
    v &= 0xffffffff
    return v - 0x100000000 if v & 0x80000000 else v


def s64(v):
    v &= 0xffffffffffffffff
    return v - 0x10000000000000000 if v & 0x8000000000000000 else v


def cvt_s32(x):                    # vcvt.s32.f32 / .f64 (round toward zero, saturate, NaN -> 0)
    x = float(x)
    if x != x: return 0
    if x >= 2147483647.0: return 2147483647
    if x <= -2147483648.0: return -2147483648
    return int(x)


def tdiv(a, b):                    # __aeabi_idiv (C truncating division)
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def tmod(a, b): return a - b * tdiv(a, b)


def ceil_eps(x):                   # u = (int)x; if (x - (double)u >= DBL_MIN) u++   (repeated idiom in 0xd34a0)
    u = cvt_s32(x)
    if x - float(u) >= DBL_MIN: u += 1
    return u


def nftz(x):
    return F(0.0) if (x != 0 and abs(x) < TINY) else x


def nmul(a, b): return nftz(F(nftz(a) * nftz(b)))
def nadd(a, b): return nftz(F(nftz(a) + nftz(b)))


class Inner:
    def __init__(self, base, blob):
        self.base = base
        self.buf = bytearray(blob)
        assert len(self.buf) == SIZE
        self.I = np.frombuffer(self.buf, dtype="<i4")
        self.Fv = np.frombuffer(self.buf, dtype="<f4")
        self.trace = []            # optional event trace (splices, search results)

    # --- accessors (byte offsets) ---
    def i(self, o): return int(self.I[o >> 2])
    def si(self, o, v): self.I[o >> 2] = s32(v)
    def f(self, o): return self.Fv[o >> 2]
    def sf(self, o, v): self.Fv[o >> 2] = F(v)
    def d(self, o): return struct.unpack_from("<d", self.buf, o)[0]
    def sd(self, o, v): struct.pack_into("<d", self.buf, o, float(v))
    def q(self, o): return struct.unpack_from("<q", self.buf, o)[0]
    def sq(self, o, v): struct.pack_into("<q", self.buf, o, s64(v))
    def b(self, o): return self.buf[o]
    def sb(self, o, v): self.buf[o] = v & 0xff
    def ptr(self, o): return (int(self.I[o >> 2]) & 0xffffffff) - self.base     # pointer field -> offset in region
    # word-index helpers (Ghidra param_1[k])
    def wi(self, k): return int(self.I[k])
    def wsi(self, k, v): self.I[k] = s32(v)
    def wf(self, k): return self.Fv[k]
    def wb(self, k): return self.buf[4 * k]
    def wsb(self, k, v): self.buf[4 * k] = v & 0xff
    def mono(self, j): return self.Fv[0xc352 + j]

    # ------------------------------------------------------------------------------------------------------------
    def biquad(self, so, src_w, dst_w, n, stride):       # 0xce62c (stride) / 0xce5c8 (stride 1); so = struct offset
        b0, b1, b2, a1, a2 = (self.f(so + 0x40 + 4 * k) for k in range(5))
        y = self.f(so + 0x54); s1 = self.f(so + 0x58); s2 = self.f(so + 0x5c)
        Fv = self.Fv
        for k in range(n):
            x = Fv[src_w + k * stride]
            y = F(s1 + F(x * b0))
            Fv[dst_w + k] = y
            s1 = F(F(F(y * a1) + F(b1 * x)) + s2)
            s2 = F(F(y * a2) + F(b2 * x))
        self.sf(so + 0x54, y); self.sf(so + 0x58, s1); self.sf(so + 0x5c, s2)

    def cdc74(self, so):
        for o in (0x54, 0x60, 0x58, 0x5c): self.si(so + o, 0)

    def wrap(self, v):
        if v < 0: return v + RING
        if v > 24999: return v - RING
        return v

    def idx2_word(self): return self.i(0x55b14) + 0x1563b     # *(p + (I(0x55b14)+0x1563a)*4 + 4)

    # ------------------------------------------------------------------------------------------------------------
    def cff54(self, a2, a3, a4, a5, a6, a7):
        self.si(0x5590c, a4)
        if a7 == 0:
            i1 = tdiv(a3, 2)
            self.si(0x55904, i1)
            i3 = self.i(0x4f5ec) * i1 + a4
            a2 = a2 - i1
            self.si(0x55908, a2); self.si(0x5590c, i3)
            if i3 < 0: self.si(0x5590c, i3 + RING)
            elif i3 > 24999: self.si(0x5590c, i3 - RING)
            self.si(0x4f5e0, 0)
        else:
            i3 = self.i(0x4f5e0); i4 = self.wi(self.idx2_word())
            self.si(0x55908, a2); i1 = 0; self.si(0x55904, 0)
            i3 = i3 - tdiv(0x20 - i4, 2)
            self.si(0x4f5e4, i3); self.si(0x4f5e0, i3)
        self.si(0x55900, i1)
        num = a2 - i1
        qq = tdiv(num, a3)
        if num - a3 * qq > 0: qq += 1
        self.si(0x55934 if a7 == 0 else 0x55938, qq)

    def cfdbc(self):
        tab = self.ptr(0x55964)
        u5 = self.i(tab)
        i4 = self.i(0x558fc); u2 = self.i(0x55998)
        self.si(0x55930, self.i(0x55924)); self.si(0x55928, u5); self.si(0x5593c, u2)
        rem = tmod(u2, i4)
        self.si(0x55940, rem); self.si(0x55950, rem)
        i3 = rem + self.i(0x5595c); self.si(0x5594c, i3)
        if i3 < 0: i3 += i4; self.si(0x5594c, i3)
        if i3 >= i4: i3 -= i4; self.si(0x5594c, i3)
        self.si(0x4f5e0, 0); self.si(0x55954, rem); self.si(0x558c8, rem); self.si(0x55958, i3)
        sbv = rem + self.i(0x4f5dc) + KN["search_window_off"]
        r2 = sbv - 1
        self.si(0x558cc, r2)
        if r2 > 25000:
            self.si(0x558cc, 24999); self.si(0x558d4, sbv - 25002); self.si(0x558d0, 0)
        else:
            self.si(0x558d4, r2); self.si(0x558d0, r2)
        self.si(0x55948, 0); self.si(0x5591c, 0); self.si(0x55920, 0); self.si(0x5592c, 7); self.sb(0x55915, 0)

    def d0094(self, a2, a3, a4, a5, a6, a7, pbest, ppos, a10):
        if a7 == 0:
            self.si(0x5590c, a4)
            if a10 == 0:
                i4 = tdiv(a3, 2)
                a4 = self.i(0x4f5ec) * i4 + a4
                self.si(0x55904, i4); self.si(0x55908, a2 - i4); self.si(0x5590c, a4)
                if a4 < 0: a4 += RING; self.si(0x5590c, a4)
                elif a4 > 24999: a4 -= RING; self.si(0x5590c, a4)
                self.sq(0x4f5e0, 0)
            else:
                i3 = self.i(0x4f5e0); i4 = self.wi(self.idx2_word())
                self.si(0x55904, 0); self.si(0x55908, a2)
                i3 = i3 - tdiv(0x20 - i4, 2)
                self.si(0x4f5e4, i3); self.si(0x4f5e0, i3)
                i4 = 0
            self.si(0x55900, i4)
        else:
            i4 = self.i(0x55904); a4 = self.i(0x5590c)
        i6 = self.i(0x558cc); i3 = self.i(0x558c8); i7 = a7 * a3 + i4
        self.si(0x558f8, a4)
        stride = self.i(0x558e8)
        Fv = self.Fv; M = 0xc352
        acc = 0.0 if KN["acc_double"] else F(0.0)
        pos = a4
        def step(acc, j, pos):
            x = Fv[M + j]; y = Fv[M + pos]
            if KN["acc_double"]: acc = acc + float(x) * float(y)
            else: acc = F(acc + F(y * x))
            pos = pos + stride
            if pos < 0: pos += RING
            elif pos > 24999: pos -= RING
            return acc, pos
        if i3 < i6:
            while True:
                acc, pos = step(acc, i3, pos)
                i3 += stride
                if not (i3 < i6): break
            self.si(0x558f8, pos)
        i3 = i3 + stride
        if i3 < self.i(0x558d4):
            while True:
                acc, pos = step(acc, i3, pos)
                i3 += stride
                if not (i3 < self.i(0x558d4)): break
            self.si(0x558f8, pos)
        acc = F(acc)
        if KN["normalised"]:              # alternative model: normalised cross-correlation (divide by sqrt(sum y^2))
            e2 = 0.0; pp = a4; jj = self.i(0x558c8)
            while jj < self.i(0x558cc):
                e2 += float(Fv[M + pp]) ** 2; pp = (pp + stride) % RING; jj += stride
            acc = F(float(acc) / (e2 ** 0.5 + 1e-9))
        if KN["metric_ulp"]: acc = np.nextafter(acc, F(np.inf) if KN["metric_ulp"] > 0 else F(-np.inf))
        diff = F(acc - self.f(pbest))
        if i7 == i4 or cvt_s32(diff) >= 0:
            self.sf(pbest, acc); self.si(ppos, a4)
            a4 = self.i(0x5590c)
            self.si(0x55900, i7)
        else:
            i7 = self.i(0x55900)
        a4 = self.i(0x4f5ec) * a3 + a4
        self.si(0x5590c, a4)
        if a4 < 0: self.si(0x5590c, a4 + RING)
        elif a4 > 24999: self.si(0x5590c, a4 - RING)
        self.si(0x4f5e0, self.i(0x4f5e4) + i7)

    def d2a0c(self, a2, a3, a4):
        a2 = a2 + a3 - 1
        neg = a2 < 0
        if neg: a2 += RING
        flag = 0; val = 0
        if (not neg) and a2 > 24999: a2 -= RING
        q = self.d(0x4f5b8)
        i1 = cvt_s32(float(a2) * q); i4 = cvt_s32(q * float(a4))
        i3 = i1 + i4 - 0x186a
        if i3 < 1: i3 = 0
        else: i4 = i4 - i3
        I = self.I
        if i4 > 0:
            base = i1 + 0x13dc2
            j = 0; found = I[base] == 1
            while not found:
                j += 1
                if j == i4: break
                found = I[base + j] == 1
            if found: flag = 1; val = j
        if i3 != 0:
            base = 0x13dc2
            j = 0; found = I[base] == 1
            while not found:
                j += 1
                if j == i3: return flag, val
                found = I[base + j] == 1
            flag = 1; val = j + i4
        return flag, val

    def d2b58(self):
        i5 = self.i(0x55970); self.si(0x55928, i5)
        if i5 <= self.i(0x5592c):
            if self.b(0x55aa5) and not self.b(0x55aa4):
                self.sb(0x55aa5, 0)
                if self.i(0x55de4) < self.i(0x55de0):
                    if self.i(0x55ddc) == self.i(0x55de8): self.sb(0x55aa4, 1)
                elif self.q(0x55978) >= self.i(0x55aa0):
                    self.sb(0x55aa4, 1); self.si(0x55de8, self.i(0x55ddc))
            if i5 == 0:
                if self.b(0x55914) == 0: return 1
            elif self.b(0x55914) == 0:
                if self.b(0x55a21): return 1
                if self.b(0x55aa4) == 0: return 1
                self.sb(0x55dd8, 1)
                if self.i(0x4f5ec) < 0: self.si(0x55b18, 0)
                self.sb(0x55914, 1); self.si(0x5591c, 0)
            i5 = self.i(0x5591c)
            if i5 == 0:
                self.cfdbc(); i5 = self.i(0x5591c)
            i1 = self.i(0x55928)
            goto = None
            if i1 < 1:
                i2 = self.i(0x55934); i3 = 0
            else:
                i2 = self.i(0x55934); i3 = 0
                if i5 < i2:
                    while True:
                        i3 += 1
                        self.d0094(self.i(0x4f5d4), self.i(0x4f5d8), self.i(0x5594c), self.i(0x55950), self.i(0x4f5dc), i5,
                                   0x55948, 0x55958, 0)
                        i1 = self.i(0x55928)
                        i5 = self.i(0x5591c) + 1; self.si(0x5591c, i5)
                        if i1 <= i3:
                            goto = "2f88" if self.i(0x55934) == i5 else "2cfc"
                            break
                        i2 = self.i(0x55934)
                        if not (i5 < i2): break
            if goto == "2f88" or (goto is None and i2 == i5):
                i2 = self.i(0x4f5ec) * -tdiv(0x20 - self.wi(self.idx2_word()), 2) + self.i(0x55958)
                self.si(0x55910, i2)
                if i2 < 0: self.si(0x55910, i2 + RING)
                elif i2 > 24999: self.si(0x55910, i2 - RING)
                i1 = self.i(0x55928)
            if i3 < i1:
                ib = self.i(0x55920)
                if ib < self.i(0x55938):
                    while True:
                        i3 += 1
                        self.d0094(0x20, self.wi(self.idx2_word()), self.i(0x55910), self.i(0x55950), self.i(0x4f5dc), ib,
                                   0x55948, 0x55958, 1)
                        i5 = self.i(0x5591c) + 1; self.si(0x5591c, i5)
                        ib = self.i(0x55920) + 1; self.si(0x55920, ib)
                        if self.i(0x55928) <= i3: break
                        if not (ib < self.i(0x55938)): break
            if i5 == self.i(0x55930):
                if self.i(0x4f5ec) == 1:
                    flag, _ = self.d2a0c(self.i(0x5594c), self.i(0x4f5d0), self.i(0x4f5e0) + self.i(0x4f5d0) * 2)
                else:
                    flag, _ = self.d2a0c(self.i(0x5594c), -self.i(0x4f5e0), self.i(0x4f5d0) * 3)
                self.sb(0x55ae0, flag); self.si(0x5595c, 0); self.sb(0x55915, 1)
                self.trace.append(("search", self.i(0x4f5e0), self.i(0x55958), float(self.f(0x55948)), flag))
        return 1

    def cf9e8(self):                # splice for t > 1 (mode 1): jump = search lag * sign + int(acc)
        if self.b(0x55ae0):
            self.si(0x4f5e0, 0); self.si(0x55958, self.i(0x5594c)); self.sb(0x55ae0, 0)
        if self.b(0x55915) == 0:
            self.si(0x4f5e0, 0)
            if self.b(0x55a58): j = self._cfb60()
            else: j = self.i(0x4f608)
        else:
            if self.b(0x55a58) == 0:
                j = self.i(0x4f5e0) * self.i(0x4f5ec) + self.i(0x4f608)
                if KN["fixed_jump"]: j = self.i(0x4f608)
                self.si(0x4f5e8, 0); self.sq(0x559a8, j)
                self.si(0x4f5fc, self.i(0x4f5a0))
                self.si(0x4f5a0, self.i(0x55958) if not KN["fixed_jump"] else self.wrap(self.i(0x4f5a0) + j))
                self.si(0x4f5a8, self.i(0x4f5a8) - j); self.sd(0x4f600, self.d(0x4f600) - float(j))
                self.sq(0x559a0, self.q(0x559a0) + j)
                self.trace.append(("splice+", j, self.i(0x4f5a0)))
                return
            self.si(0x4f5e0, 0)
            j = self._cfb60()
        self.sq(0x559a8, j); self.si(0x4f5e8, 0)
        r = j + self.i(0x4f5a0)
        self.si(0x4f5fc, self.i(0x4f5a0)); self.si(0x4f5a8, self.i(0x4f5a8) - j)
        self.sd(0x4f600, self.d(0x4f600) - float(j)); self.si(0x4f5a0, self.wrap(r))
        self.sq(0x559a0, self.q(0x559a0) + j)
        self.trace.append(("splice+", j, self.i(0x4f5a0)))

    def _cfb60(self):
        d3 = self.d(0x55a60); self.sq(0x55a60, 0)
        d3 = self.d(0x4f600) - d3
        self.sb(0x55a58, 0)
        j = cvt_s32(d3)
        self.sd(0x4f600, d3); self.si(0x4f608, j)
        return j

    # ------------------------------------------------------------------------------------------------------------
    def d34a0(self):
        self.cff54(self.i(0x4f5d4), self.i(0x4f5d8), self.i(0x5594c), self.i(0x55950), self.i(0x4f5dc), 0)
        self.cff54(0x20, self.wi(self.idx2_word()), self.i(0x5594c), self.i(0x55950), self.i(0x4f5dc), 1)
        d16 = self.d(0x4f5f0)
        i11 = self.i(0x55934) + self.i(0x55938)
        self.si(0x55ddc, self.i(0x55ddc) + 1); self.sb(0x55aa5, 1)
        if d16 <= 1.0 and d16 <= 0.0 and not (d16 < 0.0):          # d16 == 0
            self.sb(0x559d0, 1)
            if self.b(0x55a9d) == 0:
                d17 = self.d(0x559b8); u = self.q(0x55978); self.sd(0x559c0, d17)
                x = (d17 + ((float(u) - self.d(0x559e8)) - 1.0)) / (d17 * float(self.i(0x559b0))) + float(self.q(0x559d8))
                i = ceil_eps(x)
                self.sq(0x559f0, i)
                if self.b(0x559c8):
                    self.sq(0x559d8, i - 1); self.buf[0x559e8:0x559f0] = self.buf[0x55a08:0x55a10]; self.sq(0x559e0, u - 1)
            else:
                self.buf[0x559c0:0x559c8] = self.buf[0x559b8:0x559c0]
                self.sq(0x559f0, 0); self.buf[0x559e8:0x559f0] = self.buf[0x55a00:0x55a08]
            lo, hi = self.i(0x55988), self.i(0x5598c); u20 = 0
            return self._d3900(lo, hi, u20)
        neg = d16 < 0.0
        self.sb(0x559d0, 0)
        acc = self.d(0x4f600); seg = float(self.i(0x4f5c8))
        def y_of():
            return (acc + seg) / -d16 if neg else (seg - acc) / d16
        u = self.q(0x55978)
        if self.b(0x55a9d) == 0:
            d19 = float(self.i(0x559b0)); d18 = float(self.q(0x559d8)); d17 = self.d(0x559e8); d23 = self.d(0x559c0)
            x = (((float(u) - d17) - 1.0) + d23) / (d23 * d19) + d18
            u3 = ceil_eps(x)
            self.sq(0x559f0, u3)
            l70 = ceil_eps(y_of())
            if self.b(0x559c8):
                d17 = self.d(0x55a08); self.sq(0x559d8, u3 - 1); self.sd(0x559e8, d17); self.sq(0x559e0, u - 1)
                d18 = float(u3 - 1)
            u9 = s32(self.i(0x4f5d0) - self.i(0x4f5e8))
            if l70 < u9: l70 = u9
            d23 = self.d(0x559b8)
            u20 = u + l70; self.sq(0x55990, u20); self.sd(0x559c0, d23)
            z = (d23 + ((float(u20) - d17) - 1.0)) / (d19 * d23) + d18
            u9 = ceil_eps(z)
            l60 = u9 - u3
            self.sq(0x55988, l60)
        else:
            d17 = self.d(0x559b8); self.sd(0x559c0, d17); self.sq(0x559f0, 0)
            l70 = ceil_eps(y_of())
            u13 = s32(self.i(0x4f5d0) - self.i(0x4f5e8)); u3 = self.i(0x55a98)
            if l70 < u13: l70 = u13
            u20 = u + l70; self.sq(0x55990, u20)
            if l70 >= u3:
                d19 = self.d(0x55a00); self.sd(0x559e8, d19); self.sq(0x559f0, 1)
                z = (d17 + ((float(u20) - d19) - 1.0)) / (d17 * float(self.i(0x559b0))) + float(self.q(0x559d8))
                l60 = ceil_eps(z); self.sq(0x55988, l60)
            else:
                l60 = 0; self.sq(0x55988, 0)
        self.si(0x5596c, l60)
        self.si(0x5595c, cvt_s32(acc + d16 * float(l70)))
        i10 = s32(l60)
        if u < 31:
            i10 = s32(l60 - 1); self.si(0x5596c, i10); self.sq(0x55988, l60 - 1)
        if neg:
            if i10 < 1:
                self.sb(0x559d1, 1)
                return self._d3900(self.i(0x55988), self.i(0x5598c), l70)
            i5 = tdiv(i11, i10)
        else:
            i5 = tdiv(i11, i10) if i10 > 0 else i11
        self.si(0x55924, i11)
        i4 = i5 + 1; i8 = i10 * i4 - i11
        tab = self.ptr(0x55964)
        if i4 < 2:
            self.si(0x559cc, i8)
            while i8 < i10:
                i10 = i10 - i8; i8 += 1
                self.si(tab + (i10 - 1) * 4, i4); i10 = self.i(0x5596c)
        else:
            self.si(0x559cc, 0)
            k = 0
            if i8 > 0:
                while True:
                    i10 = i10 - k; k += 1
                    self.si(tab + (i10 - 1) * 4, i5)
                    if k == i8: break
                    i10 = self.i(0x5596c)
                i10 = self.i(0x5596c)
            while i8 < i10:
                i10 = i10 - i8; i8 += 1
                self.si(tab + (i10 - 1) * 4, i4); i10 = self.i(0x5596c)
        lo, hi = self.i(0x55988), self.i(0x5598c)
        self.si(0x55968, lo)
        return self._d3900(lo, hi, l70)

    def _d3900(self, lo, hi, u20):
        v = self.q(0x559a0) + u20
        self.sb(0x55914, 0); self.sq(0x55998, v)
        if ((hi << 32) | (lo & 0xffffffff)) < 1:
            self.sb(0x559d1, 1); self.sq(0x55968, 0)

    # ------------------------------------------------------------------------------------------------------------
    def _sum20(self, i4, wrap_at, dbl):           # |mono| sums used by 0xd4998 / 0xd7740 (two wrap variants)
        Fv = self.Fv; M = 0xc352
        s = 0.0 if dbl else F(0.0)
        def add(s, x):
            return s + float(abs(x)) if dbl else F(s + abs(x))
        if i4 < wrap_at:
            for k in range(20): s = add(s, Fv[M + i4 + k])
        else:
            n1 = (wrap_at + 19 - i4) if not dbl else (25000 - i4)
            for k in range(max(n1, 0)): s = add(s, Fv[M + i4 + k])
            n2 = i4 - (wrap_at - 1)
            for k in range(n2): s = add(s, Fv[M + k])
        return s

    def _probe_pos(self, R):
        L = self.i(0x4f5d0)
        lhs = self.q(0x55af0) + L + 0x12
        if lhs >= self.i(0x4f5a8): i4 = self.i(0x4f5a4) - 0x14
        else: i4 = s32(R + self.i(0x55af0) + L)
        if i4 < 25000:
            if i4 < 0: i4 += RING
        else: i4 -= RING
        return i4

    def d4998(self):                # splice decision for t < 1 (mode -1)
        if self.b(0x55a58) == 0:
            if self.b(0x55915) == 0:
                d12 = self.d(0x4f600); i6 = self.i(0x4f5a0)
                i4 = i6 + cvt_s32(d12)
                if i4 < 0: i4 += RING
                f2 = self._sum20(i4, 0x6194, False)
                u9 = self.i(0x4f5a8)
                d13 = self._sum20(self._probe_pos(i6), 0x6195, True)
                bv = self._bv(d13)
                if self._do_splice(f2, bv):
                    i7 = self.i(0x4f608)
                    self.si(0x55afc, 0); self.si(0x4f5e0, 0); self.si(0x4f5e8, 0); self.sq(0x559a8, i7)
                    self.si(0x4f5fc, i6); self.si(0x4f5a8, u9 - i7); self.sd(0x4f600, d12 - float(i7))
                    self.si(0x4f5a0, self.wrap(i6 + i7))
                    self.sq(0x559a0, i7 + self.q(0x559a0))
                    self.si(0x4f5c8, self.i(0x4f5cc))
                    self.trace.append(("splice-", i7, self.i(0x4f5a0)))
                    self.d34a0()
                    self.sd(0x55ae8, d13); return
                i4b = self.i(0x55afc); i6b = self.i(0x4f5c8) + self.i(0x4f5cc)
            else:
                i7 = self.i(0x4f5a0)
                i6 = self.i(0x4f5e0) * self.i(0x4f5ec) + self.i(0x4f608)
                if KN["fixed_jump"]: i6 = self.i(0x4f608)
                i4 = i7 + i6
                if i4 < 0: i4 += RING
                f2 = self._sum20(i4, 0x6194, False)
                u9 = self.i(0x4f5a8)
                d13 = self._sum20(self._probe_pos(i7), 0x6195, True)
                bv = self._bv(d13)
                if self._do_splice(f2, bv):
                    self.sq(0x559a8, i6); self.si(0x55afc, 0); self.si(0x4f5e8, 0)
                    self.sq(0x559a0, i6 + self.q(0x559a0))
                    self.si(0x4f5a8, u9 - i6)
                    self.si(0x4f5a0, self.i(0x55958) if not KN["fixed_jump"] else self.wrap(i7 + i6))
                    self.si(0x4f5fc, i7)
                    self.si(0x4f5c8, self.i(0x4f5cc))
                    self.sd(0x4f600, self.d(0x4f600) - float(i6))
                    self.trace.append(("splice-", i6, self.i(0x4f5a0)))
                    self.d34a0()
                    self.sd(0x55ae8, d13); return
                i4b = self.i(0x55afc); i6b = self.i(0x4f5c8) + self.i(0x4f5cc)
            self.si(0x5591c, 0); self.sb(0x55ae0, 0); self.si(0x4f5c8, i6b); self.si(0x55afc, i4b + 1)
            self.trace.append(("defer-", i6b))
            self.d34a0()
        else:
            u9 = self.i(0x4f5a8)
            d13 = self._sum20(self._probe_pos(self.i(0x4f5a0)), 0x6195, True)
            self.si(0x4f5e0, 0)
            d12 = self.d(0x4f600) - self.d(0x55a60)
            self.sb(0x55a58, 0); self.sq(0x55a60, 0); self.si(0x4f5e8, 0)
            i4 = cvt_s32(d12)
            self.si(0x4f608, i4); self.sq(0x559a8, i4)
            self.si(0x4f5a8, u9 - i4)
            r = i4 + self.i(0x4f5a0)
            self.si(0x4f5fc, self.i(0x4f5a0)); self.sd(0x4f600, d12 - float(i4)); self.si(0x4f5a0, self.wrap(r))
            self.sq(0x559a0, i4 + self.q(0x559a0))
            self.si(0x4f5c8, self.i(0x4f5cc))
            self.d34a0()
        self.sd(0x55ae8, d13)

    def _bv(self, d13):
        if self.d(0x55ae8) <= self.d(0x55ad8): return False
        if self.d(0x55ad8) < d13: return False
        return True

    def _do_splice(self, f2, bv):
        return (((0.0001 < self.d(0x55ae8)) or (float(f2) <= 0.0001)) and
                (self.b(0x55ae0) == 0 or self.i(0x55b00) <= self.i(0x55afc))) or bv or self.i(0x55b14) == 1

    # ------------------------------------------------------------------------------------------------------------
    def d7440(self, n):
        tot = n + self.i(0x55b04)
        if tot > 2999:
            n = n + (3000 - tot); self.si(0x55b04, 3000)
        else:
            self.si(0x55b04, tot)
        rpos = self.i(0x55b08); room = RING - rpos
        BQ = 0x55d38; OUT = 0x55b24 >> 2; Fv = self.Fv; M = 0xc352
        if n > room:
            self.biquad(BQ, M + rpos, OUT, room, 1)
            if room > 0:
                s = self.f(0x55b0c)
                for k in range(room): s = F(s + abs(Fv[M + rpos + k]))
                self.sf(0x55b0c, s); self.si(0x55b08, room + rpos)
            rem = n - room
            if rem > 0:
                s = self.f(0x55b0c)
                for k in range(rem): s = F(s + abs(Fv[M + k]))
                self.sf(0x55b0c, s)
            self.si(0x55b08, rem)
            self.biquad(BQ, M, OUT + room, rem, 1)
        else:
            self.biquad(BQ, M + rpos, OUT, n, 1)
            if n < 1:
                i4 = self.i(0x55b08)
            else:
                s = self.f(0x55b0c)
                for k in range(n): s = F(s + abs(Fv[M + rpos + k]))
                i4 = self.i(0x55b08) + n
                self.sf(0x55b0c, s); self.si(0x55b08, i4)
            if i4 > 24999: self.si(0x55b08, 0)
        if n > 0:
            s = self.f(0x55b10)
            for k in range(n): s = F(s + abs(Fv[OUT + k]))
            self.sf(0x55b10, s)
        if self.i(0x55b04) > 2999:
            s = self.f(0x55b0c)
            if not (s < F(1.1920929e-07)):
                r = F(self.f(0x55b10) / s)
                self.sf(0x55b1c, r); self.si(0x55b18, 1 if r >= self.f(0x55b20) else 0)
            self.cdc74(BQ)
            self.sf(0x55b0c, 0.0); self.si(0x55b04, 0); self.si(0x55b08, self.i(0x4f5a0)); self.si(0x55b10, 0)

    def d0f58(self):
        d11 = float(self.i(0x559b0)) * self.d(0x559b8)
        iv4 = s32(self.i(0x4f5c4) * self.i(4 * (self.i(0x55b14) + 0x15630)))   # disasm 0xd0fd4 (Ghidra drops the x20)
        self.sq(0x55ab0, 0x100000000); self.sb(0x55ac0, 1)
        iv6 = cvt_s32(d11) + 2
        m = self.i(0x4f5ec)
        def tail(iv6, set_both=True):
            self.si(0x55ac4, iv6); self.si(0x55abc, iv6)
            self.si(0x55a50, iv6); self.si(0x55acc, 14000)
        eps = F(1.1920929e-07)
        if m == -1 or m == 0 or m != 1:
            if m == -1:
                self.si(0x55a40, iv4 + iv6)
                f10 = F(F(1.0) - self.f(0x4f5f8)); f9 = F(iv4)
                f8 = F(f10 - F(f9 * self.f(0x55df0)))
                d12 = 1411200.0 if not (f8 > eps) else float(cvt_s32(F(f9 / f10)))
            else:
                d12 = float(iv4 * 100); self.si(0x55a40, iv6)
            iv2 = cvt_s32(d12 / d11); self.si(0x55ab8, iv2)
            if iv2 > 1:
                iv6 = iv6 * (iv2 + 3); iv7 = self.i(0x55ac8)
                self.si(0x55ac4, iv7 + tdiv(iv6 - iv4, iv2 - 1))
                iv6 = iv7 + tdiv(iv4 + iv6, iv2 - 1)
                self.si(0x55abc, iv6)
                self.si(0x55a50, iv6); self.si(0x55acc, 14000); return
            return tail(iv6)
        d12 = self.d(0x4f5f0)
        if not (d12 >= 1.0):
            self.si(0x55a40, iv4 + iv6)
            f10 = F(self.f(0x4f5f8) - F(1.0)); f9 = F(iv4)
            f8 = F(f10 - F(f9 * self.f(0x55df0)))
            d12 = 1411200.0 if not (f8 > eps) else float(cvt_s32(F(f9 / f10)))
            iv2 = cvt_s32(d12 / d11); self.si(0x55ab8, iv2)
            iv6 = iv6 * (iv2 + 3) + iv4
            if iv2 >= 2: iv6 = tdiv(iv6, iv2 - 1) + self.i(0x55ac8)
            return tail(iv6)
        d13 = float(iv4)
        iv4b = cvt_s32(d13 / d11); iv5 = cvt_s32(d12 * d13)
        self.si(0x55ab8, iv4b); self.si(0x55a40, iv5 + iv6)
        if iv4b > 1: iv6 = tdiv(iv6 * (iv4b + 3) + iv5, iv4b - 1) + self.i(0x55ac8)
        return tail(iv6)

    # ------------------------------------------------------------------------------------------------------------
    def _reset_common(self, fV10, fV3):
        """shared part of the two 0xd7740 re-init paths (flag 0x559c9): crossfade L, window, acc, counters"""
        self.wsi(0x13d74, fV10)
        idx = self.wi(0x156c5)
        if fV10 < 0x7d1 and fV3 < 0x7d1:
            self.l8c = self.wi(idx + 0x13d66); self.wsi(idx + 0x13d64, self.l8c)
        d28 = float(fV10); d30 = d28 * self.d(0x4f5f0)
        self.wsi(0x13d7a, fV10); self.wsb(0x1562f, 0)
        self.sd(0x4f600, d30)
        if d28 < d30: self.sd(0x4f600, -(d30 - float(F(fV10))))
        else: self.sd(0x4f600, 0.0)

    def _reset_fields(self):
        d30 = self.d(0x559d8 + 0x40)               # word 0x15686
        lo = cvt_s32(d30); hi = -1 if lo < 0 else 0
        self.sd(0x15684 * 4, d30); self.sd(0x1567a * 4, d30)
        self.sq(0x1567e * 4, 1)
        for k in (0x1565e, 0x15678, 0x15660): self.wsi(k, lo); self.wsi(k + 1, hi)
        for k in (0x15668, 0x15669, 0x15664, 0x15665, 0x15666, 0x15667, 0x15676, 0x15677, 0x15647, 0x15658, 0x1563d, 0x1563e,
                  0x15640, 0x15641, 0x15642, 0x15643, 0x1564c):
            self.wsi(k, 0)
        self.wsb(0x15645, 0); self.wsi(0x15646, -1); self.sb(0x55915, 0)

    def _seg_q(self, fV20, fV10abs):
        if F(fV20 * self.wf(0x1577e)) < fV10abs:
            v = F(fV20 / fV10abs)
            self.sq(0x156bc * 4, int(v) if v == v else 0)
        else:
            self.sq(0x156bc * 4, 25000)

    def _idx_switch(self, full):
        """segment-index switch at a segment boundary: idx (word 0x156c5) <- next idx (0x156c6), new seg/L/window;
        full=True also recomputes the search windows 0x13d75/0x13d77 (modes 0 and +1)."""
        cur = self.wi(0x156c5); nxt = self.wi(0x156c6)
        if KN["fixed_idx"] is not None: nxt = cur
        if cur == nxt:
            if self.wb(0x1562f):
                Ln = cvt_s32(F(self.wi(0x13d73)))
                self.wsi(0x13d74, Ln)
                if Ln < 0x7d1 and self.wi(0x13d73) < 0x7d1:
                    self.l8c = self.wi(cur + 0x13d66); self.wsi(cur + 0x13d64, self.l8c)
                else:
                    self.l8c = self.wi(cur + 0x13d64)
                self.wsb(0x1562f, 0)
            return
        u = self.wi(0x13d71)
        seg = s32(self.wi(nxt + 0x15630) * u)
        self.l8c = self.wi(nxt + 0x13d66)
        self.wsi(0x156c5, nxt); self.wsi(nxt + 0x13d64, self.l8c)
        self.wsi(0x13d73, seg); self.wsi(0x13d72, seg); self.wsb(0x1562f, 0)
        fu = F(u); fs = F(seg)
        if full:
            f0 = self.wf(0); f1 = self.wf(1)
            fa = F(self.wi(nxt + 0x1569c)); fb = F(self.wi(nxt + 0x1569a))
            self.wsi(0x13d77, cvt_s32(F(F(fa * f0) * fu)))
            self.wsi(0x13d74, cvt_s32(fs))
            self.wsi(0x13d75, cvt_s32(F(F(fu * fb) * f1)))
        else:
            self.wsi(0x13d74, cvt_s32(fs))
        self.trace.append(("idx", nxt, seg))

    def _splice_plain(self, a):
        """read index += a (no search), crossfade restarts (LAB_000d9754 / mode-0 boundary)"""
        R = self.wi(0x13d68)
        self.wsi(0x13d7a, 0); self.wsi(0x13d7f, R)
        self.wsi(0x13d68, self.wrap(R + a))
        self.sq(0x15668 * 4, self.q(0x15668 * 4) + a)
        self.wsi(0x13d6a, self.wi(0x13d6a) - a)
        self.sd(0x4f600, self.d(0x4f600) - float(a))

    def _xf(self, R, k, L, win_off):
        """crossfade frame: new = ring[R] * w[k] + ring[old] * w[L-1-k] (NEON, flush-to-zero); old = word 0x13d7f"""
        o = self.wi(0x13d7f) + 1
        Fv = self.Fv
        w = win_off >> 2
        n0, n1 = Fv[2 + 2 * R], Fv[3 + 2 * R]
        o0, o1 = Fv[2 * o], Fv[2 * o + 1]
        wa0, wa1 = Fv[w + 2 * k], Fv[w + 2 * k + 1]
        wb0, wb1 = Fv[w + 2 * (L - k) - 2], Fv[w + 2 * (L - k) - 1]
        out = (nadd(nmul(n0, wa0), nmul(o0, wb0)), nadd(nmul(n1, wa1), nmul(o1, wb1)))
        self.wsi(0x13d7a, k + 1)
        self.wsi(0x13d7f, 0 if o > 24999 else o)
        return out

    def _tail(self, R, outs, out):
        outs.append(out)
        self.sq(0x15668 * 4, self.q(0x15668 * 4) + 1)
        acc = self.d(0x4f600) + self.d(0x4f5f0)
        self.wsi(0x13d68, 0 if R > 24999 else R)
        self.sq(0x1565e * 4, self.q(0x1565e * 4) + 1)
        self.wsi(0x13d6a, self.wi(0x13d6a) - 1)
        self.sd(0x4f600, acc)

    def _onset_pair(self, i11):
        """onset gate: flags at (i11 - 5) and i11 (ring positions, wrapped, decimated by 0.25)"""
        i7 = i11 - 5
        if i7 < 25000:
            if i7 < 0: i7 = i11 + 0x61a3
        else: i7 = i11 - 0x61ad
        i7b = i11
        if i11 > 24999: i7b = i11 - 25000
        if i11 < 25000 and i7b < 0: i7b += 25000
        q = self.d(0x4f5b8)
        fa = self.wi(cvt_s32(float(i7) * q) + 0x13dc2)
        fb = self.wi(cvt_s32(q * float(i7b)) + 0x13dc2)
        return fa, fb

    def d7740(self, n_in, inbuf, n_out):
        """inbuf: list of (L, R) float32 pairs (x 32767 domain). Returns (list of n_out (L, R) pairs, return value)."""
        idx = self.wi(0x156c5)
        self.l8c = self.wi(idx + 0x13d64)
        self.sq(0x1567e * 4, self.q(0x1567e * 4) + 1)
        bV15 = (self.wb(0x15692) == 0 and self.b(0x559c9) == 0)
        if self.b(0x559c9) == 0:
            if self.wb(0x15672):
                fv12 = s32(self.wi(0x13d71) * self.wi(idx + 0x15630))
                self.wsi(0x13d73, fv12); self.wsi(0x13d72, fv12)
                self._seg_q(F(fv12), abs(F(self.wf(0x156be) - F(1.0))))
                for k in (0x15647, 0x15658, 0x1563d, 0x1563e, 0x15643, 0x1564c, 0x15640, 0x15641, 0x15642): self.wsi(k, 0)
                self.wsb(0x15645, 0); self.wsi(0x15646, -1); self.sb(0x55915, 0)
                self.d34a0()
                self.wsb(0x15672, 0)
                self.d0f58()
                self.wsb(0x1577b, 1)
        else:
            fV3 = s32(self.wi(0x13d71) * self.wi(idx + 0x15630))
            self.wsi(0x13d72, fV3); self.wsi(0x13d73, fV3)
            fV20 = F(fV3)
            fV10abs = abs(F(self.wf(0x156be) - F(1.0)))
            self.wsi(0x13d6b, cvt_s32(float(n_in) * self.d(0x4f5b8)))
            flag = self.wb(0x15672)
            self._seg_q(fV20, fV10abs)
            fV10 = cvt_s32(fV20)
            self._reset_common(fV10, fV3)
            if flag == 0:
                self._reset_fields()
                self.d34a0()
                self.sb(0x559c9, 0); self.wsi(0x156ac, 0); self.wsb(0x156b0, 1); self.wsi(0x15777, 0); self.wsb(0x156a9, 0)
                if self.wb(0x1577b) == 0:
                    self.wsi(0x15778, self.wi(0x15778) + 1)
                else:
                    self.wsb(0x1577b, 0); self.wsi(0x1577a, 1); self.wsi(0x15778, 0)
            else:
                self.wsb(0x15672, 0)
                self._reset_fields()
                self.d34a0()
                self.wsb(0x15672, 0); self.sb(0x559c9, 0)
                self.d0f58()
                self.wsi(0x15777, 0); self.wsb(0x156a9, 0); self.wsi(0x15778, 0); self.wsi(0x1577a, 1); self.wsb(0x1577b, 0)
            bV15 = False
        # ---- input: stereo ring, mono (L+R) ring, decimated biquad, onset detector ----
        env2 = self.wf(0x13dbb)
        rinv = F(F(1.0) / env2) if not (float(env2) < 131.072) else F(0.0076293945)
        if self.wi(0x13d74) <= self.wi(0x13d7a): self.wsb(0x1562c, 0)
        Wp = self.wi(0x13d69)
        q25 = self.d(0x4f5b8)
        nd = cvt_s32(q25 * float(n_in))
        j0 = cvt_s32(q25 * float(Wp)); self.wsi(0x13d6b, j0)
        Fv = self.Fv; M = 0xc352
        def put(f, pair):
            Fv[2 + 2 * f] = pair[0]; Fv[3 + 2 * f] = pair[1]; Fv[M + f] = F(F(pair[0]) + F(pair[1]))
        dec = self.wi(0x13d6c)
        if n_in + Wp < 25000:
            for k in range(n_in): put(Wp + k, inbuf[k])
            if bV15: self.biquad(0x4f630, M + Wp, 0x124fa + j0, nd, dec)
        else:
            n1 = 25000 - Wp; n2 = n_in - n1
            for k in range(max(n1, 0)): put(Wp + k, inbuf[k])
            if bV15: self.biquad(0x4f630, M + Wp, 0x124fa + j0, cvt_s32(float(n1) * q25), dec)
            for k in range(max(n2, 0)): put(k, inbuf[n1 + k])
            if bV15: self.biquad(0x4f630, M, 0x124fa, cvt_s32(float(n2) * q25), dec)
        Wn = n_in + self.wi(0x13d69)
        self.wsi(0x13d69, Wn - 25000 if Wn > 24999 else Wn)
        self.wsi(0x13d6a, self.wi(0x13d6a) + n_in)
        if bV15:
            if nd > 0:
                j = self.wi(0x13d6b)
                c_up0, c_up1, c_dn0, c_dn1 = self.wf(0x13db4), self.wf(0x13db5), self.wf(0x13db6), self.wf(0x13db7)
                g0, g1 = self.wf(0x13db8), self.wf(0x13db9)
                e1 = self.wf(0x13dba); e2 = env2
                for _ in range(nd):
                    x = abs(Fv[0x124fa + j])
                    if x > e1: c0, c1 = c_up0, c_up1
                    else: c0, c1 = c_dn0, c_dn1
                    e1 = F(F(x * c0) + F(e1 * c1))
                    e2 = F(F(g0 * x) + F(g1 * e2))
                    r = F(rinv * e1)
                    v = self.wi(0x13dbd)
                    if F(self.wi(0x13dc1)) < r:
                        if v == 0 and self.wi(0x13dbe) == 0:
                            v = self.wi(0x13dbc); self.wsi(0x13dbd, v); self.wsi(0x13dc1, cvt_s32(r))
                        self.wsi(0x13dbe, 1)
                    elif r > F(3.0):
                        if v == 0 and self.wi(0x13dbe) == 0 and self.wi(0x13dc0) == 0:
                            v = self.wi(0x13dbc); self.wsi(0x13dbd, v); self.wsi(0x13dc1, cvt_s32(r))
                        self.wsi(0x13dbe, 1)
                    else:
                        self.wsi(0x13dbe, 0)
                    if v < 1:
                        c = self.wi(0x13dc0); self.wsi(j + 0x13dc2, 0)
                        if c > 0: self.wsi(0x13dc0, c - 1)
                    else:
                        self.wsi(0x13dbd, v - 1); self.wsi(j + 0x13dc2, 1)
                        if v - 1 == 0: self.wsi(0x13dc0, self.wi(0x13dbf))
                    j += 1
                    if j > 0x1869: j = 0
                Fv[0x13dba] = e1; Fv[0x13dbb] = e2
                self.wsi(0x13d6b, j)
        else:
            self.wsi(0x13d6b, tdiv(self.wi(0x13d69), dec))
        if self.b(0x559d1):
            self.wsi(0x15647, 0); self.cfdbc(); self.sb(0x559d1, 0)
        # ---- output ----
        m = self.wi(0x13d7b)
        outs = []
        ret = 0
        if m == 0:
            for _ in range(n_out):
                a = cvt_s32(self.d(0x4f600)); self.wsi(0x13d82, a)
                k = self.wi(0x13d7a); L = self.wi(0x13d74); R = self.wi(0x13d68)
                xf = False
                if a == 0:
                    xf = k < L
                else:
                    if k < L: xf = True
                    else:
                        self._idx_switch(True)
                        self._splice_plain(a); self.trace.append(("splice0", a, self.wi(0x13d68)))
                        R = self.wi(0x13d68); k = 0; L = self.wi(0x13d74)
                        xf = not (L < 1)
                if xf:
                    win = self.wi(self.wi(0x156c5) + 0x13d64) - self.base
                    out = self._xf(R, k, L, win); R = self.wi(0x13d68) + 1
                else:
                    out = (Fv[2 + 2 * R], Fv[3 + 2 * R]); R = R + 1
                self._tail(R, outs, out)
            ret = 0; self.wsi(0x156ac, 0); self.wsb(0x156b0, 0)
        elif m == 1:
            if self.wb(0x15776):
                d6e = self.d(0x1566e * 4)
                nn = cvt_s32(d6e * float(self.wi(0x1566c))) if cvt_s32(d6e) < 1 else self.wi(0x1566c)
                self.d7440(nn)
            for _ in range(n_out):
                a = cvt_s32(self.d(0x4f600)); k = self.wi(0x13d7a); L = self.wi(0x13d74); self.wsi(0x13d82, a)
                R = self.wi(0x13d68)
                act = "copy"
                if k < L: act = "xf"
                else:
                    c = self.wb(0x15692)
                    path = None
                    if a < 0:
                        path = "9820" if c else "984c"
                    else:
                        if c == 0:
                            if a < self.wi(0x13d72):
                                fa, fb = self._onset_pair(R + a + L)
                                if fa == 0 and fb == 1: act = "onset"
                                path = "done"
                            elif a < 1: path = "984c"
                            else: path = "9820"
                        else: path = "9820"
                    if path == "984c":
                        fa, fb = self._onset_pair(L + R)
                        if fa == 0 and fb == 1: act = "onset"
                    elif path == "9820":
                        if a >= self.wi(0x13d72):
                            self._idx_switch(True)
                            if c == 0:
                                ret = 1
                                self.cf9e8(); self.d34a0()
                                self.wsi(0x156ac, 0); self.wsb(0x156b0, 0)
                            else:
                                a = self.wi(0x13d82); self.wsi(0x156ac, 0); self.wsb(0x156b0, 0); ret = 1
                                self.wsb(0x1562c, 1); self._splice_plain(a); self.d34a0()
                            k = self.wi(0x13d7a); L = self.wi(0x13d74); R = self.wi(0x13d68)
                            if k < L: act = "xf"
                    if act == "onset":
                        self.wsb(0x1562c, 1); self._splice_plain(a); self.trace.append(("onset+", a, self.wi(0x13d68)))
                        self.d34a0()
                        k = self.wi(0x13d7a); L = self.wi(0x13d74); R = self.wi(0x13d68)
                        act = "xf" if k < L else "copy"
                if act == "xf":
                    out = self._xf(R, k, L, self.l8c - self.base); R = self.wi(0x13d68) + 1
                else:
                    out = (Fv[2 + 2 * R], Fv[3 + 2 * R]); R = R + 1
                self._tail(R, outs, out)
        elif m == -1 and n_out > 0:
            for _ in range(n_out):
                a = cvt_s32(self.d(0x4f600)); k = self.wi(0x13d7a); L = self.wi(0x13d74); self.wsi(0x13d82, a)
                R = self.wi(0x13d68)
                act = "copy"
                if k < L: act = "xf"
                else:
                    c = self.wb(0x15692); seg = self.wi(0x13d72)
                    path = None
                    if a < 1 and c == 0:
                        if -seg < a:
                            fa, fb = self._onset_pair(L + R)
                            if fa == 0 and fb == 1: path = "8fa0"
                        else: path = "8eb8"
                    else:
                        if a <= -seg: path = "8eb8"
                        elif c == 0 and a >= 0:
                            fa, fb = self._onset_pair(R + a + L)
                            if fa == 0 and fb == 1: path = "8fa0"
                    if path == "8eb8":
                        self._idx_switch(False)
                        if c:
                            a = self.wi(0x13d82); self.wsi(0x156ac, 0); self.wsb(0x156b0, 0); ret = 1
                            path = "8fa0"
                        else:
                            ret = 1
                            self.d4998(); self.wsb(0x156b0, 0); self.wsi(0x156ac, 0)
                            k = self.wi(0x13d7a); L = self.wi(0x13d74); R = self.wi(0x13d68)
                            if k < L: act = "xf"
                    if path == "8fa0":
                        L = self.wi(0x13d74)
                        i7 = self._probe_pos_8fa0(L)
                        self.sd(0x156ba * 4, self._sum20(i7, 0x6195, True))
                        self.wsb(0x1562c, 1)
                        self._splice_plain(a); self.trace.append(("onset-", a, self.wi(0x13d68)))
                        self.wsi(0x13d72, self.wi(0x13d73)); self.wsi(0x156bf, 0)
                        self.d34a0()
                        k = self.wi(0x13d7a); L = self.wi(0x13d74); R = self.wi(0x13d68)
                        if k < L: act = "xf"
                if act == "xf":
                    out = self._xf(R, k, L, self.l8c - self.base); R = self.wi(0x13d68) + 1
                else:
                    out = (Fv[2 + 2 * R], Fv[3 + 2 * R]); R = R + 1
                self._tail(R, outs, out)
        # ---- search step (once per call) ----
        if self.wb(0x15692) == 0 and self.wb(0x15674) == 0:
            c = self.wi(0x1565a)
            if c <= self.wi(0x1565b) - self.wi(0x15673):
                if c < 1:
                    c = 1; self.wsi(0x1565a, 1); off = 0
                else: off = (c - 1) * 4
                v = self.i(self.ptr(0x15659 * 4) + off)
                self.wsi(0x1565c, v)
                if v > 0 and self.wb(0x156a7) == 0:
                    self.d2b58(); c = self.wi(0x1565a)
            self.wsi(0x1565a, c - 1)
        self.wsi(0x15658, self.wi(0x15658) + 1)
        self.wsb(0x156a7, 0); self.sb(0x55a9d, 0)
        self.wsi(0x15682, self.wi(0x15680)); self.wsi(0x15683, self.wi(0x15681))
        self.wsi(0x156ac, self.wi(0x156ac) + 1)
        return outs, ret

    def _probe_pos_8fa0(self, L):
        lhs = self.q(0x156bc * 4) + L + 0x12
        if lhs >= self.wi(0x13d6a): i7 = self.wi(0x13d69) - 0x14
        else: i7 = s32(self.wi(0x13d68) + self.wi(0x156bc) + L)
        if i7 < 25000:
            if i7 < 0: i7 += 25000
        else: i7 -= 25000
        return i7

    # ------------------------------------------------------------------------------------------------------------
    # 0xd1430(inner, t, ratio, flag): per-t-interval stretch parameters (thresholds: disassembly 0xd14ac..0xd22c4)
    #  (factor, 1569a, 1569b, 1569c, 1569d, seg0, seg1 [x20 frames], window-pair source word, 1563a, 1563b, 1563c,
    #   mode 156aa, 156ab, 156c0)
    T1430 = {
        "1":  (0x3f333333, 0x3c, 0x78, 0x18, 0x60, 0x20, 0x40, 0x156a2, 0x10, 4, 0x40, 5, 2, 2),   # 1.5 < t < 3
        "a":  (0x3f800000, 0x3c, 0x3c, 0x18, 0x18, 0x28, 0x50, 0x156a4, 8, 4, 4, 0, 2, 0),         # t < 0.4
        "b":  (0x3f800000, 0x3c, 0x3c, 0x18, 0x18, 0x28, 0x50, 0x156a4, 8, 4, 4, 1, 2, 2),         # 0.4 <= t < 0.8, ratio > 1.2
        "c":  (0x3f800000, 0x3c, 0x3c, 0x18, 0x18, 0x20, 0x40, 0x156a2, 8, 4, 4, 1, 1, 2),         # 0.4 <= t < 0.8, ratio <= 1.2
        "d":  (0x3f800000, 0x28, 0x28, 0x28, 0x28, 0x20, 0x40, 0x156a2, 0x10, 0x40, 0x40, 2, 2, 2),  # 0.8 <= t < 1, r > 1.2
        "e":  (0x3f800000, 0x28, 0x28, 0x28, 0x28, 0x10, 0x20, 0x1569e, 8, 4, 4, 2, 1, 2),         # 0.8 <= t < 1, r <= 1.2
        "f":  (0x3f800000, 0x28, 0x50, 0x28, 0x28, 0x28, 0x50, 0x156a4, 0x10, 0x40, 0x40, 3, 2, 2),  # 1 <= t <= 1.3, r > 1.2
        "g":  (0x3f800000, 0x28, 0x50, 0x28, 0x44, 0x18, 0x30, 0x156a0, 8, 4, 0x40, 3, 1, 2),       # 1 <= t <= 1.3, r <= 1.2
        "3":  (0x3f333333, 0x28, 0x50, 0x28, 0x65, 0x28, 0x50, 0x156a4, 0x10, 4, 0x40, 4, 2, 2),    # 1.3 < t <= 1.5, r > 1.2
        "4":  (0x3f333333, 0x28, 0x50, 0x28, 0x65, 0x20, 0x40, 0x156a2, 0x10, 4, 0x40, 4, 1, 2),    # 1.3 < t <= 1.5, r <= 1.2
        "5":  (0x3e99999a, 0x3c, 0x78, 0x18, 0x60, 0x20, 0x40, 0x156a2, 8, 4, 0x40, 6, 2, 2),       # 3 <= t < 3.5
        "6":  (0x3e800000, 0x3c, 0x78, 0x18, 0x60, 0x20, 0x40, 0x156a2, 8, 4, 0x40, 7, 2, 2),       # t >= 3.5
    }

    @staticmethod
    def d1430_branch(t, r):
        t = F(t); r = F(r)
        if not (t < F(3.5)): return "6"
        if not (t < F(3.0)): return "5"
        if t > F(1.5): return "1"
        if not (t <= F(1.3)): return "3" if r > F(1.2) else "4"
        if t >= F(1.0): return "f" if r > F(1.2) else "g"
        if not (t < F(0.8)): return "d" if r > F(1.2) else "e"
        if not (t < F(0.4)): return "b" if r > F(1.2) else "c"
        return "a"

    def d1430(self, t, r, flag):
        t = F(t); r = F(r)
        idx = self.wi(0x156c5)
        old = self.wi(idx + 0x15630)
        self.buf[0x15670 * 4:0x15672 * 4] = self.buf[0x1566e * 4:0x15670 * 4]
        self.Fv[0x156be] = t
        self.sd(0x1566e * 4, float(r))
        br = self.d1430_branch(t, r)
        fac, a9a, a9b, a9c, a9d, s0, s1, wsrc, x3a, x3b, x3c, m_aa, m_ab, m_c0 = self.T1430[br]
        if br == "6":
            f16 = F(300.0) if t > F(4.0) else F(F(t - F(1.0)) * F(100.0))
        elif br == "a" and t < F(0.25):
            f16 = F(-75.0)
        else:
            f16 = F(F(t - F(1.0)) * F(100.0))
        l40 = (f16 < F(-100.0)) if not (br == "a" and t < F(0.25)) and not (br == "6" and t > F(4.0)) else False
        I = self.I
        I[0] = fac; I[0x1569a] = a9a; I[0x1569b] = a9b; I[0x1569c] = a9c; I[0x1569d] = a9d
        I[0x15630] = s0; I[0x15631] = s1
        self.buf[0x13d66 * 4:0x13d68 * 4] = self.buf[wsrc * 4:wsrc * 4 + 8]
        I[0x1563a] = x3a; I[0x1563b] = x3b; I[0x1563c] = x3c; I[0x156aa] = m_aa; I[0x156ab] = m_ab; I[0x156c0] = m_c0
        fac_f = self.Fv[0]
        self.Fv[1] = fac_f
        if self.wi(idx + 0x15630) != old: self.wsb(0x1562f, 1)
        f13 = F(self.wi(idx + 0x1569c)); f12 = F(self.wi(idx + 0x1569a))
        I[0x13d76] = 0x20
        self.Fv[0x1562d] = f16
        f15 = F(self.wi(0x13d71))
        I[0x13d77] = cvt_s32(F(F(f13 * fac_f) * f15))
        I[0x13d75] = cvt_s32(F(f15 * F(f12 * fac_f)))
        if not l40 and not (f16 > F(300.0)):
            v = F(F(f16 + F(100.0)) / F(100.0))
            if v > F(4.0): v = F(4.0)
            elif v < F(0.0): v = F(0.0)
            self.Fv[0x13d7e] = v
            s = F(f16 * F(0.01))
            I[0x13d7b] = 1 if s > 0 else (-1 if s < 0 else 0)
            self.sd(0x13d7c * 4, float(s))
        self.wsb(0x15672, flag)
