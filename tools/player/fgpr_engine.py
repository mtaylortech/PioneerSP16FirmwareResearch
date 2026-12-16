"""A-H004 part 2 (own code, from the worker/critic loop): composed pure-Python model of the 1.60 TimeStretchFGPR render path (mode 2, M.TMP):
  0xdd224 (render: n, speed copy, end-of-source, 220.5 accumulator -> 0xd33cc, source position)
   -> 0xdcec4: t = f32(speed/ratio) -> 0xd1430 on change; 0xdcda4 (resampler need); clamp t to [0.005, 4];
      0xd0b98 (when +0x50c40); 0xcf900/0xcf808 (input request); 0xde3c8 (reader read, zero outside [0, len));
      x 32767.0f (NEON); 0xd7740 (inner stretcher, fgpr_inner.py); 0xdc9d8 (x 1/32767, AA biquad, linear resampler,
      fgpr_output.py); 0xce554 (post biquad, only if ratio <= 1.0).
State = memory images: the FGPR object (FG bytes at its rig address), the inner region (fgpr_inner.Inner), the inner
output buffer *(+0x50bd8) and the carry buffer *(+0x50c0c).  Inputs per block: the reader (frames j -> (L, R)), the
speed value pushed through vt slot 11 (flag 0, 0xdf898: writes +0x7c f32, +0x50a38 double, +0x50c10 = 1) and the ratio
(+0x50a48 double, 0xdba20).  The initial images are taken at the first 0xdd224 entry of the voice (see check_fgpr.py).
Not modelled: reverse (+0x50a20/21), the AA coefficient ramp (0xce69c state change), 0xd0b98 branches other than the
ones exercised (raises), the 0xdba20 coefficient load."""
import struct, math
import numpy as np
import fgpr_inner as FI
import fgpr_output as M4                # 0xdc9d8 output stage (A-H004 part 1 model, + the 0xce69c ramp)

F = np.float32
A = 0x50000
SCALE_IN = F(32767.0)                  # .bss 0xb82138 (written by .init_array 0x1229c)
SCALE_OUT = F(1.0 / 32767.0)           # .bss 0xb82130


_TAB = None
DBAF4, DBAF8 = None, None


def aa_table():
    """the 1.60 table at 0x835508 (5 x 1201 float32), read from the pinned app named by SP16_APP (not stored here)"""
    global _TAB, DBAF4, DBAF8
    if _TAB is None:
        import os, hashlib
        data = open(os.environ["SP16_APP"], "rb").read()
        assert hashlib.sha256(data).hexdigest() == "3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464", \
            "not the 1.60 EP085_Main_R"
        phoff, = struct.unpack_from("<I", data, 0x1c); phent, phnum = struct.unpack_from("<HH", data, 0x2a)
        def off(va):
            for i in range(phnum):
                t, o, v, _, fsz = struct.unpack_from("<IIIII", data, phoff + i * phent)
                if t == 1 and v <= va < v + fsz: return o + va - v
            raise KeyError(hex(va))
        _TAB = np.frombuffer(data, dtype="<f4", count=5 * 1201 + 16, offset=off(0x835508)).copy()
        DBAF4 = struct.unpack_from("<f", data, off(0xdbaf4))[0]; DBAF8 = struct.unpack_from("<f", data, off(0xdbaf8))[0]
    return _TAB


KNE = dict(table_off=0, ce554_strict=False)     # C3 plants (defaults = the 1.60 behaviour)


class Engine:
    def __init__(self, fg_base, fg_img, inner_base, inner_img, bd8_img, c0c_img, reader, length):
        self.fb = fg_base; self.fg = bytearray(fg_img)
        self.inner = FI.Inner(inner_base, inner_img)
        self.bd8 = bytearray(bd8_img); self.c0c = bytearray(c0c_img)
        self.reader = reader; self.length = length
        self.trace = []
        aa_table()

    # FGPR accessors (byte offsets from the FGPR object)
    def i(self, o): return struct.unpack_from("<i", self.fg, o)[0]
    def si(self, o, v): struct.pack_into("<i", self.fg, o, FI.s32(v))
    def f(self, o): return F(struct.unpack_from("<f", self.fg, o)[0])
    def sf(self, o, v): struct.pack_into("<f", self.fg, o, float(F(v)))
    def d(self, o): return struct.unpack_from("<d", self.fg, o)[0]
    def sd(self, o, v): struct.pack_into("<d", self.fg, o, float(v))
    def b(self, o): return self.fg[o]
    def sb(self, o, v): self.fg[o] = v & 0xff

    def push_speed(self, v):            # vt slot 11 (0xdb8f0) with flag 0, the last push before render (A-F023)
        v = F(v)
        if abs(v) > F(2.0) or abs(v) < F(0.5): raise NotImplementedError("slot-11 guard branch")
        self.sf(0x7c, v); self.sd(A + 0xa38, float(v)); self.sb(A + 0xc10, 1)

    def set_ratio(self, r, cents):       # 0xdba20(this, f32 ratio, int cents), called by the PlayerUnit every block
        r = F(r)
        if r > F(2.0) or r < F(0.5): return
        self.sb(A + 0xc10, 1)
        if r >= F(1.0):
            K = F(DBAF4); inv = F(F(1.0) / r)
            s12 = F(F(r * K) - K)                       # vnmls.f32: s12 = s15*s14 - s12
            v = F(K - F(s12 * inv))                     # vmls.f32:  s14 = s14 - s12*s13
        else:
            v = F(DBAF8)
        self.sd(A + 0xa48, float(r)); self.sd(A + 0xa68, float(v))
        self.push_speed(F(self.d(A + 0xa38)))          # blx vt+0x2c (slot 11) with f32(+0x50a38), flag 0
        if cents >= 0: self.ce8f4(cents)

    def ce8f4(self, c):                  # AA coefficients from table 0x835508 (5 x 1201 floats, index = cents 0..1200)
        FA = A + 0xa80
        self.fg[FA + 0x68:FA + 0x90] = self.fg[FA:FA + 0x28]          # old coefficients -> +0x68..+0x88
        for j, off in enumerate((0, 0x4b1, 0x962, 0xe13, 0x12c4)):
            v = aa_table()[c + off + KNE['table_off']]
            struct.pack_into("<2f", self.fg, FA + 8 * j, float(v), float(v))

    # ---------------------------------------------------------------------------------------------------------
    def read(self, pos, n):              # 0xde3c8: zero outside [0, len)
        out = [(F(0), F(0))] * n
        for k in range(n):
            j = pos + k
            if 0 <= j < self.length: out[k] = self.reader(j)
        return out

    def cf808(self, req):
        m = self.inner
        if m.b(0x55a21) == 0:
            tgt = m.i(0x55a24); fill = m.i(0x4f5a8)
        else:
            fill = m.i(0x4f5a8)
            if fill + req < m.i(0x55a3c): tgt = m.i(0x55a24)
            else:
                tgt = 14000; m.sb(0x55a21, 0); m.si(0x55a24, 14000)
        if fill < tgt: req = tgt - fill; out = req
        else:
            if m.i(0x55a30) <= fill: req = 0
            out = req
        mx = m.i(0x55a4c)
        if mx < req: out = mx; req = mx
        dv = m.i(0x4f5b0); rem = FI.tmod(req, dv)
        if rem != 0: out = req + (dv - rem)
        return out

    def cf900(self, req, flag):
        m = self.inner
        if flag == 0:
            if m.b(0x55a48) == 0: return self.cf808(req)
            if m.i(0x55acc) <= m.i(0x4f5a8): return 0
            if m.i(0x55ab0) < m.i(0x55ab8):
                req = m.i(0x55abc if m.b(0x55ac0) else 0x55ac4)
        out = req
        dv = m.i(0x4f5b0); rem = FI.tmod(req, dv)
        if rem != 0: out = (dv - rem) + req
        return out

    def d0b98(self, d15):               # 0xd0b98(inner, speed): look-ahead targets after a (re)start
        m = self.inner; eps = F(1.1920929e-07)
        m.sb(0x55a20, 1); m.sb(0x55a21, 1)
        if m.b(0x55a48) != 0: return
        d16 = float(m.i(0x559b0)); d14 = m.d(0x559b8)
        m.sb(0x55a20, 0)
        i6 = FI.cvt_s32(d16 * d14)
        mode = m.i(0x4f5ec)
        if mode == -1:
            i5 = m.i(0x4f5d0); f13 = F(F(1.0) - m.f(0x4f5f8))
            i7 = m.i(0x4f5dc) if m.i(0x55a4c) < m.i(0x4f5dc) else m.i(0x55a4c)
            m.si(0x55a44, i7)
            f12 = F(i5); f11 = F(f13 - F(f12 * m.f(0x55df4)))
            p3 = 0x158880 if not (f11 > eps) else FI.cvt_s32(F(f12 / f13)) + 1
            i8 = 0 if i6 < 1 else FI.tdiv(p3, i6) + 1
            if p3 - i5 < 1: i8 = 0
            else: i8 = FI.tdiv(m.i(0x4f5d4), p3 - i5) * i8 + i8          # disasm 0xd0d50..0xd0d60
            m.si(0x55a3c, i7); m.si(0x55a24, i7)
        elif mode != 1:
            m.si(0x55a44, 0); m.si(0x55a3c, 0); m.si(0x55a24, 0); m.sb(0x55aa4, 1); m.si(0x55aa0, 0); return
        else:
            d17 = m.d(0x4f5f0)
            i7 = i6 + (m.i(0x4f5dc) + m.i(0x4f5d4)) * 2
            m.si(0x55a44, i7)
            if d17 <= 1.0:
                i8 = m.i(0x55934) + m.i(0x55938)
                f13 = F(m.i(0x4f5d0)); d18 = float(F(f13 * m.f(0x55df0)))
                p3 = 0x158880 if d17 <= d18 else FI.cvt_s32(float(f13) / d17)
                q = FI.tdiv(p3, i6)
                if q <= i8: i8 = q
                i7 = i6 * i8 + i7; m.si(0x55a44, i7)
            else:
                f13 = F(m.i(0x4f5d0)); x = float(f13) * (d17 - 1.0); x = x + x
                i7 = i7 + FI.cvt_s32(x); m.si(0x55a44, i7)
            i8 = 0
            m.si(0x55a3c, i7); m.si(0x55a24, i7)
        m.sb(0x55aa5, 1)
        i4 = FI.cvt_s32(d16 * d15) if d14 < d15 else i6
        i5 = (m.i(0x55a4c) - i4) - 1
        if i5 < 1: i6b = 1
        else: i6b = FI.cvt_s32(float(i7 + (m.i(0x55a4c) * 2 - i6) + 1) / float(i5)) + 1
        if i6b < i8: i6b = i8
        m.si(0x55aa0, FI.cvt_s32(d14 * d16 * float(i6b - 1)) + m.i(0x55980) + 1)

    def dcda4(self):
        n = self.i(0x70); d5 = self.d(A + 0xbf0); a40 = self.d(A + 0xa40)
        self.si(A + 0xbfc, self.i(A + 0xc08) + 1)
        self.sd(A + 0xbe8, d5)
        d7 = d5 + float(n) * a40
        i3 = (FI.cvt_s32(d5 + a40 * float(n - 1)) + 1) - self.i(A + 0xc08)
        self.si(A + 0xbf8, i3); self.si(A + 0xbe0, i3 + self.i(A + 0xbe0))
        self.inner.sd(0x55a18, d5); self.inner.sd(0x55a00, d7)
        if n != self.i(A + 0xa1c) and self.b(A + 0xc2c):
            self.inner.si(0x55a98, FI.cvt_s32(d7) - FI.cvt_s32(self.d(A + 0xbe8))); self.inner.sb(0x55a9d, 1)

    def ce554(self, pairs):              # post biquad at FGPR+0x50b20 (NEON 2-lane, flush-to-zero)
        o = A + 0xb20
        P = [tuple(F(x) for x in struct.unpack_from("<2f", self.fg, o + 8 * k)) for k in range(8)]
        b0, b1, b2, a1, a2 = P[0], P[1], P[2], P[3], P[4]
        y, s1, s2 = P[5], P[6], P[7]
        out = []
        for x in pairs:
            t0 = [FI.nmul(x[c], b0[c]) for c in (0, 1)]; t1 = [FI.nmul(x[c], b1[c]) for c in (0, 1)]
            t2 = [FI.nmul(x[c], b2[c]) for c in (0, 1)]
            y = tuple(FI.nadd(t0[c], s1[c]) for c in (0, 1)); out.append(y)
            s1 = tuple(FI.nadd(FI.nadd(t1[c], FI.nmul(y[c], a1[c])), s2[c]) for c in (0, 1))
            s2 = tuple(FI.nadd(t2[c], FI.nmul(y[c], a2[c])) for c in (0, 1))
        for k, v in ((5, y), (6, s1), (7, s2)): struct.pack_into("<2f", self.fg, o + 8 * k, float(v[0]), float(v[1]))
        return out

    # --- 0xdc9d8 via the part-1 model (state <-> memory image) ---
    def _st(self):
        FA = A + 0xa80
        pair = lambda o: tuple(F(x) for x in struct.unpack_from("<2f", self.fg, o))
        c00 = self.i(A + 0xc00)
        carry = [tuple(F(x) for x in struct.unpack_from("<2f", self.c0c, 8 * k)) for k in range(len(self.c0c) // 8)]
        return M4.St(ratio=self.d(A + 0xa40), bf0=self.d(A + 0xbf0), bfc=self.i(A + 0xbfc), be0=self.i(A + 0xbe0), c00=c00,
                     c04=self.i(A + 0xc04), c08=self.i(A + 0xc08), a58=self.i(A + 0xa58), a60=self.d(A + 0xa60), carry=carry,
                     coef=[pair(FA + 8 * k) for k in range(5)], ocoef=[pair(FA + 8 * k) for k in range(0xd, 0x12)],
                     z=[pair(FA + 0x28), pair(FA + 0x30), pair(FA + 0x38)], fstate=self.i(FA + 0x90), fprev=self.i(FA + 0x94),
                     thr=float(self.f(FA + 0x98)), scale=float(SCALE_OUT), n=self.i(0x70))

    def _put(self, st):
        FA = A + 0xa80
        self.sd(A + 0xbf0, st.bf0); self.sd(A + 0xa60, st.a60)
        for o, v in ((A + 0xc00, st.c00), (A + 0xc04, st.c04), (A + 0xc08, st.c08), (A + 0xa58, st.a58), (FA + 0x90, st.fstate), (FA + 0x94, st.fprev)):
            self.si(o, v)
        for k, o in enumerate((0x28, 0x30, 0x38)): struct.pack_into("<2f", self.fg, FA + o, float(st.z[k][0]), float(st.z[k][1]))
        for k, p in enumerate(st.carry[:len(self.c0c) // 8]): struct.pack_into("<2f", self.c0c, 8 * k, float(p[0]), float(p[1]))

    # ---------------------------------------------------------------------------------------------------------
    def dcec4(self, pos):
        m = self.inner
        f74 = self.f(0x74); ratio = self.d(A + 0xa48)
        self.sd(A + 0xa40, ratio)
        t = F(self.d(A + 0xa38) / ratio); self.sf(0x78, t)
        if abs(F(f74 - t)) > F(1.1920929e-07):
            self.sf(0x4c, abs(t))
            m.d1430(t, F(ratio), 1); self.trace.append(("d1430", float(t)))
            self.fg[0x74:0x78] = self.fg[0x78:0x7c]; self.sb(A + 0xc10, 0)
            self.si(A + 0xc20, 0)                        # 0xd1430 return value (r0) is overwritten below before use
        self.dcda4()
        f10 = self.f(0x74)
        if f10 < F(0.005): self.sf(0x74, 0.005); self.sf(0x78, 0.005); f9 = F(0.005)
        elif f10 > F(4.0): self.sf(0x74, 4.0); self.sf(0x78, 4.0); f9 = F(4.0)
        else: f9 = f10
        out = None
        if self.i(0x70) != 0:
            cnt = self.i(A + 0xbf8)
            self.sf(A + 0x9f8, f9)
            if self.b(A + 0xc40):
                self.d0b98(self.d(A + 0xa38)); self.sb(A + 0xc40, 0)
            req = self.cf900(cnt, self.b(A + 0xc2c))
            if self.b(A + 0xc2c): self.sb(A + 0xc40, 1)
            rp = self.i(A + 0x9ec)
            if self.b(A + 0xa20): raise NotImplementedError("reverse")
            inp = self.read(rp, req) if req else []
            self.si(A + 0x9ec, rp + req)
            inp = [(FI.nmul(SCALE_IN, a), FI.nmul(SCALE_IN, b)) for a, b in inp]
            outs, rv = m.d7740(req, inp, cnt)
            self.si(A + 0xc20, rv)
            st = self._st()
            o2, st2 = M4.dc9d8(st, outs, cnt, self.i(0x70))
            self._put(st2)
            out = o2
            if (self.d(A + 0xa40) < 1.0) if KNE['ce554_strict'] else (self.d(A + 0xa40) <= 1.0): out = self.ce554(out)
        return out

    def render(self, pos, n):
        """0xdd224(this, pos, dst, n) for the normal forward path. Returns n (L, R) float32 pairs (the 0xdd384 output)."""
        if not (0 < n <= self.i(A + 0xa1c)): raise NotImplementedError("n out of range")
        self.si(0x70, n)
        bd0 = self.i(A + 0xbd0)
        if not (abs(F(self.f(0x40) - self.f(0x7c))) <= F(1.1920929e-07)): self.fg[0x40:0x44] = self.fg[0x7c:0x80]
        if (pos & bd0) & 0x80000000: raise NotImplementedError("negative position")
        c = self.b(A + 0xa21)
        if self.b(A + 0xa20) != c: self.sb(A + 0xa20, c)
        if c: raise NotImplementedError("reverse")
        if pos >= self.length: raise NotImplementedError("end of source")
        if pos == bd0 and n != self.i(A + 0xa1c): self.inner.sb(0x55a9c, 1)
        if abs(self.f(0x40)) < F(1.1920929e-07) and abs(F(self.f(0x40) - self.f(0x44))) < F(1.1920929e-07):
            raise NotImplementedError("zero-speed silence path")
        if self.i(A + 0xc24) != self.i(A + 0xc28):
            v = 1 if self.i(A + 0xc24) != 0 else 0
            self.inner.sb(0x55a48, v)
            if v: self.inner.si(0x55ab0, 0); self.inner.sb(0x55ac0, 1)
            self.si(A + 0xc28, self.i(A + 0xc24))
        out = self.dcec4(pos)
        d10 = self.d(A + 0xa40)
        d12 = self.d(A + 0xc18) + (1.0 - self.d(A + 0xa50) / d10) * float(self.i(A + 0xa58))
        d11 = self.d(A + 0xbc0) + float(self.i(0x70)) * self.d(A + 0xa38)
        self.sd(A + 0xc18, d12); self.sd(A + 0xbc0, d11)
        if 220.5 <= d12:
            self.inner.sb(0x55a58, 1); self.inner.sd(0x55a60, self.inner.d(0x55a60) + d12)
            self.trace.append(("d33cc", d12))
            d10 = self.d(A + 0xa40); self.sd(A + 0xc18, 0.0); d11 = self.d(A + 0xbc0)
        p2 = FI.cvt_s32(d11)
        self.sd(A + 0xa50, d10)
        p2 = p2 & ~(p2 >> 31)
        self.sd(A + 0xbc8, d11); self.si(A + 0xbd0, p2); self.sb(A + 0xc2c, 0)
        return out, p2
