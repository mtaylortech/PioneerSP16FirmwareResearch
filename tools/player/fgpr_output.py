"""Own code from the worker/critic loop (A-H004 part 1 output-stage model, extended in part 2)
(coefficient ramp of 0xce69c on a filter state change).
A-H004 C4 pure-Python model (own code) of the FGPR output stage 0xdc9d8 (called from 0xdcec4 at 0xdd11c):
  (1) scale every input lane by f32 1/32767 (.bss 0xb82130, vmul.f32),
  (2) anti-alias biquad 0xce69c on FGPR+0x50a80 (TDF-II, 2 lanes; state 1 iff f32 threshold(+0x98) < f32(ratio);
      state -1 -> untouched; transitions ramp the coefficients over the block),
  (3) linear interpolation resampler: pos (double, FGPR+0x50bf0) += ratio (double +0x50a40) per output frame;
      i = trunc(pos); f = f32(pos - i); out = f32(x[i]*(1-f)) + f32(x[i+1]*f) (vmul/vadd.f32),
      x[] = carry buffer (+0x50c0c, c00 frames carried from the last call) then the new input (index i - bfc),
  (4) carry bookkeeping c08/c00/c04 and copy of the tail into the carry buffer.
NEON arithmetic: float32, round-to-nearest, denormal inputs/outputs flushed to zero (ARMv7 Advanced SIMD).
Knobs for the alternative / planted models: scale, idx_off, interp ("f32" | "f64"), bq_sign."""
import struct
import numpy as np
F = np.float32
TINY = np.float32(1.1754944e-38)


FTZ_ON = True


def ftz(x):
    x = F(x)
    if not FTZ_ON: return x
    return F(0.0) * np.sign(x) if (x != 0 and abs(x) < TINY) else x


def fmul(a, b): return ftz(F(ftz(a)) * F(ftz(b)))
def fadd(a, b): return ftz(F(ftz(a)) + F(ftz(b)))
def fsub(a, b): return ftz(F(ftz(a)) - F(ftz(b)))


def trunc(d): return int(d)                       # vcvt.s32.f64: round toward zero


class St:
    """fields of FGPR (+0x50000 offsets) that 0xdc9d8 reads/writes, plus the filter struct at +0x50a80"""
    def __init__(self, **kw): self.__dict__.update(kw)
    def copy(self):
        s = St(**self.__dict__); s.carry = [tuple(p) for p in self.carry]; s.coef = [tuple(c) for c in self.coef]
        s.ocoef = [tuple(c) for c in self.ocoef]; s.z = [tuple(c) for c in self.z]; return s


def biquad(st, buf, n, ratio_f32, bq_sign=1.0):
    prev = st.fstate
    new = -1 if not (F(st.thr) < F(ratio_f32)) else 1
    st.fprev = prev; st.fstate = new
    if prev == new:
        if prev == -1: return
        b0, b1, b2, a1, a2 = st.coef
        s1, s2 = st.z[1], st.z[2]                 # +0x30 (s1), +0x38 (s2); +0x28 = last output
        y = st.z[0]
        for k in range(n):
            x = buf[k]
            y = tuple(fadd(fmul(x[c], b0[c]), s1[c]) for c in (0, 1))
            buf[k] = y
            t1 = tuple(fadd(fmul(x[c], b1[c]), fmul(y[c], F(bq_sign) * a1[c])) for c in (0, 1))
            s1 = tuple(fadd(t1[c], s2[c]) for c in (0, 1))
            s2 = tuple(fadd(fmul(x[c], b2[c]), fmul(y[c], a2[c])) for c in (0, 1))
        st.z = [y, s1, s2]
        return
    # state change (A-H004 part 2): linear coefficient ramp over this call's n frames (0xce69c, NEON, flush-to-zero).
    # off -> on: from identity (1,0,0,0,0) to coef (+0x00..+0x20); on -> off: from the saved coefs (+0x68..+0x88) to
    # identity. step = (end - start) * f32(1/n); each frame uses the current coefs, then adds the step.
    inv = F(F(1.0) / F(n + RAMP_N_OFF))
    one = (F(1.0), F(1.0)); zero = (F(0.0), F(0.0))
    start = [one, zero, zero, zero, zero] if new == 1 else list(st.ocoef)
    end = list(st.coef) if new == 1 else [one, zero, zero, zero, zero]
    step = [tuple(fmul(fsub(end[j][c], start[j][c]), inv) for c in (0, 1)) for j in range(5)]
    cur = [tuple(v) for v in start]
    s1, s2 = st.z[1], st.z[2]; y = st.z[0]
    for k in range(n):
        x = buf[k]; b0, b1, b2, a1, a2 = cur
        y = tuple(fadd(fmul(x[c], b0[c]), s1[c]) for c in (0, 1))
        buf[k] = y
        t1 = tuple(fadd(fmul(x[c], b1[c]), fmul(y[c], F(bq_sign) * a1[c])) for c in (0, 1))
        s1 = tuple(fadd(t1[c], s2[c]) for c in (0, 1))
        s2 = tuple(fadd(fmul(x[c], b2[c]), fmul(y[c], a2[c])) for c in (0, 1))
        cur = [tuple(fadd(cur[j][c], step[j][c]) for c in (0, 1)) for j in range(5)]
    st.z = [y, s1, s2] if new == 1 else [y, zero, zero]


RAMP_N_OFF = 0          # C3 plant (0 = the 1.60 behaviour)


def dc9d8(st, inbuf, cnt, n, scale=None, idx_off=0, interp="f32", bq_sign=1.0, ftz_on=True):
    global FTZ_ON
    FTZ_ON = ftz_on
    try:
        return _dc9d8(st, inbuf, cnt, n, scale, idx_off, interp, bq_sign)
    finally:
        FTZ_ON = True


def _dc9d8(st, inbuf, cnt, n, scale, idx_off, interp, bq_sign):
    st = st.copy(); scale = F(st.scale) if scale is None else F(scale)
    x = [(fmul(a, scale), fmul(b, scale)) for a, b in inbuf[:cnt]]
    biquad(st, x, cnt, F(st.ratio), bq_sign)
    out = []
    carry = st.carry
    iVar5 = st.c00
    if iVar5 > 0:
        while len(carry) <= iVar5: carry.append((F(0), F(0)))
        carry[iVar5] = x[0]
    iVar2 = st.c00
    st.a58 = iVar5
    def interp_pair(x0, x1, d14, i12):
        fr = d14 - float(i12)
        st.a60 = fr
        if interp == "f64":
            return tuple(F(float(x0[c]) * (1.0 - fr) + float(x1[c]) * fr) for c in (0, 1))
        f = F(fr); omf = fsub(F(1.0), f)
        return tuple(fadd(fmul(x0[c], omf), fmul(x1[c], f)) for c in (0, 1))
    iVar6 = 0; iVar7 = 0
    d14 = st.bf0
    go_main = True
    if iVar2 < 1:
        iVar9 = n
        local_34 = iVar2 - iVar7
        if iVar9 <= iVar6: go_main = False
        else: i12 = trunc(d14)
    else:
        iVar9 = n
        if iVar9 < 1:
            local_34 = iVar2 - iVar7; go_main = False
        else:
            i12 = trunc(d14)
            if i12 - st.c04 < iVar2:
                iVar1 = i12 - st.c04
                while True:
                    iVar7 = iVar1
                    x0 = carry[iVar7 + idx_off]; x1 = carry[iVar7 + 1 + idx_off]
                    iVar2 = st.c00
                    iVar6 += 1
                    out.append(interp_pair(x0, x1, d14, i12))
                    d14 = st.bf0 + st.ratio; st.bf0 = d14
                    if iVar2 <= iVar7:
                        local_34 = iVar2 - iVar7
                        if iVar9 <= iVar6: go_main = False
                        else: i12 = trunc(d14)
                        break
                    if iVar9 <= iVar6:
                        local_34 = iVar2 - iVar7; go_main = False; break
                    i12 = trunc(d14); iVar1 = i12 - st.c04
                    if not (i12 - st.c04 < iVar2):
                        local_34 = iVar2 - iVar7; break
            else:
                local_34 = iVar2 - iVar7
    if go_main:
        while True:
            iVar6 += 1
            j = i12 - st.bfc
            x0 = x[j + idx_off]; x1 = x[j + 1 + idx_off]
            out.append(interp_pair(x0, x1, d14, i12))
            d14 = st.bf0 + st.ratio; st.bf0 = d14
            if iVar9 <= iVar6: break
            i12 = trunc(d14)
    # LAB_000dcbd0
    iv6 = st.be0 - 1; st.c08 = iv6
    iv5 = (iv6 - trunc(d14)) + 1
    if iv5 < 0: iv5 = 0
    st.c00 = iv5
    st.c04 = (iv6 - iv5) + 1
    if cnt < iv5:
        old = list(carry)
        for k in range(max(local_34, 0)): carry[k] = old[iVar7 + 1 + k]
        for k in range(max(iv5 - local_34, 0)):
            while len(carry) <= iVar2 + 1 + k: carry.append((F(0), F(0)))
            carry[iVar2 + 1 + k] = x[k]
    elif iv5 != 0:
        for k in range(iv5):
            while len(carry) <= k: carry.append((F(0), F(0)))
            carry[k] = x[cnt - iv5 + k]
    st.carry = carry
    return out, st
