# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""prj::StepData (1.60) — independent Python model of the step record, its lock words and the accessor value laws.

Own code (cycle 007, H007); contains no firmware bytes. Pure Python (struct, math only); reads no emulator state.
Table data the accessors look up in the firmware (companion slots, FX sub-slot table T, the juce::Range of each
parameter) are *parameters* of this model: the harness reads them from the binary and passes them in.

Record (152 bytes, little-endian):
    +0 int32 track   (-127 = empty, else 0..15)
    +4 int32 step    (-126 = empty, else 0..63)
    +8 int32 trigger type (default 15; valid {0, 8, 9, 10, 11, 12, 15})
    +12 + 4*slot, slot 0..34: lock word = idx (bits 0-7) | value22 (bits 8-29, signed) | vct (bits 30-31)
Empty lock value = -32768 (word 0x3f8000xx). Slots 0-22 carry ParamIndex 0-22, slots 23-28 / 29-34 FX unit 0 / 1.

Accessors use slot arithmetic without bounds checks, so the model works on a buffer that may be longer than 152 bytes
(out-of-range indices then write past the record exactly as the firmware does).
"""
import math
import struct

RECORD = 152
HEADER = 12
NSLOTS = 35
EMPTY = -32768
EMPTY_TRACK, EMPTY_STEP, DEFAULT_TYPE = -127, -126, 15
VALID_TYPE_MASK = 0x9f01            # bit t set <=> type t valid (0..15)
COMP_BASE = 1411200                 # ordinal 1..3 split base (32 s x 44100 Hz)
K_WRITE = 2097151.0                 # f32 0x49fffff8
K_READ_BITS = 0x35000004            # f32 1/2097151 (rounded)
MAGIC = 6755399441055744.0          # 1.5 * 2^52: x + MAGIC leaves round-half-even(x) in the low word
PARAM_FLOAT_IDX = (5, 6, 7, 8)      # ParamIndex ordinals handled by the float/normalised accessors


# ---------------------------------------------------------------------------------------------------------------
# bit helpers
def u32(x): return x & 0xffffffff
def s32(x): x &= 0xffffffff; return x - (1 << 32) if x & 0x80000000 else x
def sext22(x): x &= 0x3fffff; return x - (1 << 22) if x & 0x200000 else x


def f32_bits(x):
    """Round a Python float (exact double) to IEEE single, round-to-nearest-even, overflow -> inf. Returns bits."""
    if math.isnan(x):
        b = struct.unpack("<Q", struct.pack("<d", x))[0]
        return ((b >> 32) & 0x80000000) | 0x7f800000 | 0x400000 | ((b >> 29) & 0x3fffff)
    try:
        return struct.unpack("<I", struct.pack("<f", x))[0]
    except OverflowError:
        # |x| > FLT_MAX: rounds to inf iff |x| >= FLT_MAX + 1/2 ulp(FLT_MAX) = 2^128 - 2^103, else to FLT_MAX
        big = 2.0 ** 128 - 2.0 ** 103
        mag = 0x7f800000 if abs(x) >= big else 0x7f7fffff
        return (0x80000000 if x < 0 else 0) | mag


def bits_f32(b): return struct.unpack("<f", struct.pack("<I", b & 0xffffffff))[0]
def is_nan32(b): return (b & 0x7f800000) == 0x7f800000 and (b & 0x7fffff) != 0


def f32_mul(a_bits, b_bits):
    """VFP vmul.f32 (FPSCR DN = 0, FZ = 0): NaN operand -> first NaN operand, quieted."""
    for x in (a_bits, b_bits):
        if is_nan32(x): return x | 0x400000
    a, b = bits_f32(a_bits), bits_f32(b_bits)
    if (math.isinf(a) and b == 0) or (math.isinf(b) and a == 0): return 0x7fc00000     # default NaN
    return f32_bits(a * b)


def f32_div(a_bits, b_bits):
    for x in (a_bits, b_bits):
        if is_nan32(x): return x | 0x400000
    a, b = bits_f32(a_bits), bits_f32(b_bits)
    if b == 0:
        if a == 0: return 0x7fc00000
        neg = (a_bits ^ b_bits) & 0x80000000
        return neg | 0x7f800000
    if math.isinf(a) and math.isinf(b): return 0x7fc00000
    return f32_bits(a / b)


def f32_add(a_bits, b_bits):
    for x in (a_bits, b_bits):
        if is_nan32(x): return x | 0x400000
    a, b = bits_f32(a_bits), bits_f32(b_bits)
    if math.isinf(a) and math.isinf(b) and a != b: return 0x7fc00000
    return f32_bits(a + b)


def i2f(i): return f32_bits(float(s32(i)))          # vcvt.f32.s32 (exact int -> RNE single)


def f2i_trunc(b):
    """vcvt.s32.f32 (round toward zero, saturating; NaN -> 0)."""
    if is_nan32(b): return 0
    x = bits_f32(b)
    if math.isinf(x): return 0x7fffffff if x > 0 else -0x80000000
    t = int(x)          # toward zero
    return max(-0x80000000, min(0x7fffffff, t))


def f32_to_f64_bits(b):
    """vcvt.f64.f32 (DN = 0): NaN keeps payload, quieted."""
    if is_nan32(b):
        return ((b & 0x80000000) << 32) | 0x7ff8000000000000 | ((b & 0x3fffff) << 29)
    return struct.unpack("<Q", struct.pack("<d", bits_f32(b)))[0]


def magic_low(b):
    """vcvt.f64.f32 then vadd.f64 with 1.5*2^52, low word of the double (vmov r, r, d) as signed int32."""
    d = f32_to_f64_bits(b)
    if (d >> 52) & 0x7ff == 0x7ff:                  # NaN or inf: x + MAGIC = x (NaN stays the same quiet NaN)
        return s32(d & 0xffffffff)
    x = struct.unpack("<d", struct.pack("<Q", d))[0] + MAGIC
    return s32(struct.unpack("<Q", struct.pack("<d", x))[0] & 0xffffffff)


def clamp22(r):
    """Writer clamp after the magic rounding: r < -2^22 -> 0, r >= 2^22 -> -1, else the low 22 bits (no saturation)."""
    if r < -0x400000: return 0
    if r >= 0x400000: return -1
    return sext22(r)


# ---------------------------------------------------------------------------------------------------------------
# record
def new_buffer(size=RECORD, fill=0):
    return bytearray([fill]) * size


def rd32(buf, off): return struct.unpack_from("<I", buf, off)[0]
def wr32(buf, off, v): struct.pack_into("<I", buf, off, v & 0xffffffff)


def slot_off(slot): return HEADER + 4 * slot


def pack(idx, value22, vct): return (idx & 0xff) | ((value22 & 0x3fffff) << 8) | ((vct & 3) << 30)
def unpack(w): return w & 0xff, sext22(w >> 8), (w >> 30) & 3


def set_field(buf, slot, value):             # bfi value22 only (idx byte and vct untouched)
    o = slot_off(slot); w = rd32(buf, o)
    wr32(buf, o, (w & ~(0x3fffff << 8)) | ((value & 0x3fffff) << 8))


def set_idx(buf, slot, idx): buf[slot_off(slot)] = idx & 0xff


def set_vct(buf, slot, vct):
    o = slot_off(slot) + 3; buf[o] = (buf[o] & 0x3f) | ((vct & 3) << 6)


def get_field(buf, slot): return sext22(rd32(buf, slot_off(slot)) >> 8)


def ctor(buf, ttype=DEFAULT_TYPE):
    """StepData(type): header (-127, -126, type); slot k (0-22) = pack(k, EMPTY, 0); 23-28 / 29-34 = pack(5+j, EMPTY, 0)."""
    struct.pack_into("<iii", buf, 0, EMPTY_TRACK, EMPTY_STEP, s32(ttype))
    for s in range(NSLOTS):
        idx = s if s < 23 else 5 + (s - 23) % 6
        wr32(buf, slot_off(s), pack(idx, EMPTY, 0))
    return buf


def header(buf): return struct.unpack_from("<iii", buf, 0)


def is_programmed(buf):
    t, s, _ = header(buf)
    return int(t != EMPTY_TRACK and s != EMPTY_STEP)


def is_empty(buf):                           # the companion test next to isProgrammed (inverse)
    return 1 - is_programmed(buf)


def check_validity(buf, counter):
    """Sanitise the header; counter (int&) += 1 per invalid field. Returns (counter, n_logs) where n_logs counts the
    'first error' log/assert calls (made when the counter was 0 before the increment)."""
    t, s, ty = header(buf); logs = 0
    if t != EMPTY_TRACK and not (0 <= t <= 15):
        logs += counter == 0; counter += 1; t = EMPTY_TRACK
    if s != EMPTY_STEP and not (0 <= s <= 63):
        logs += counter == 0; counter += 1; s = EMPTY_STEP
    if not (0 <= ty <= 15 and (VALID_TYPE_MASK >> ty) & 1):
        logs += counter == 0; counter += 1; ty = DEFAULT_TYPE
    struct.pack_into("<iii", buf, 0, t, s, ty)
    return counter, logs


# ---------------------------------------------------------------------------------------------------------------
# ParamIndex accessors
def only_index(buf, idx, v, vct, comp):
    """Raw-integer writer (all ordinals except 5-8). Ordinals 1-3 split v at COMP_BASE: quotient (trunc) into the
    companion slot comp[idx-1] (value field only; 0 -> EMPTY), remainder into the own slot."""
    idx &= 0xffffffff; v = s32(v)
    if 5 <= idx <= 8: return
    if 1 <= idx <= 3:
        q = int(abs(v) // COMP_BASE) * (1 if v >= 0 else -1)
        set_field(buf, comp[idx - 1], EMPTY if q == 0 else q)
        set_field(buf, idx, v - COMP_BASE * q)
        slot = idx
    else:
        slot = idx & 0x7f
        set_field(buf, slot, v)
    set_idx(buf, slot, idx); set_vct(buf, slot, vct)


def get_index(buf, idx, comp):
    """Raw-integer reader: 5-8 -> EMPTY; 1-3 add COMP_BASE * companion unless the companion is EMPTY."""
    idx &= 0xffffffff
    if 5 <= idx <= 8: return EMPTY
    v = get_field(buf, idx & 0x7f)
    if 1 <= idx <= 3:
        q = get_field(buf, comp[idx - 1])
        if q != EMPTY: v = s32(v + COMP_BASE * q)
    return v


def _norm_write(fbits):
    """Shared writer tail: f32(x * 2097151) -> round-half-even via the magic double -> clamp22."""
    return clamp22(magic_low(f32_mul(fbits, f32_bits(K_WRITE))))


def as_float(buf, idx, vbits, vct):
    """Float writer, ordinals 5-8 only (others: no write). trunc(v) == -32768 stores EMPTY."""
    if not (5 <= idx <= 8): return
    val = EMPTY if f2i_trunc(vbits) == EMPTY else _norm_write(vbits)
    set_field(buf, idx, val); set_idx(buf, idx, idx); set_vct(buf, idx, vct)


def _read_norm(v):
    """Shared float reader: (float)v == -32768.0 -> -32768.0, else f32(trunc(v) * f32(1/2097151))."""
    fb = i2f(v)
    if bits_f32(fb) == -32768.0: return fb
    return f32_mul(i2f(f2i_trunc(fb)), K_READ_BITS)


def get_float(buf, idx):
    if not (5 <= idx <= 8): return f32_bits(-32768.0)
    return _read_norm(get_field(buf, idx))


def _norm_index(i, rng):
    lo, hi = rng
    num = i2f(s32(i - lo)); den = i2f(s32((hi - 1) - lo))
    return _norm_write(f32_div(num, den))


def as_index(buf, idx, i, b, vct, ranges_w):
    """Index writer, ordinals 5-8 only: v = (i - lo) / (hi - 1 - lo) with the juce::Range chosen by (idx, b)."""
    if not (5 <= idx <= 8): return
    i = s32(i)
    val = EMPTY if i == EMPTY else _norm_index(i, ranges_w[(idx, 1 if b else 0)])
    set_field(buf, idx, val); set_idx(buf, idx, idx); set_vct(buf, idx, vct)


def _denorm(v, rng):
    lo, hi = rng
    s13 = f32_mul(i2f(v), K_READ_BITS)
    prod = f32_mul(s13, i2f(s32((hi - 1) - lo)))
    return magic_low(f32_add(i2f(lo), prod))         # vmla.f32 (non-fused): product rounded, then the sum


def get_as_index(buf, idx, b, ranges_r):
    if not (5 <= idx <= 8): return EMPTY
    v = get_field(buf, idx)
    if v == EMPTY: return EMPTY
    return _denorm(v, ranges_r[(idx, 1 if b else 0)])


# ---------------------------------------------------------------------------------------------------------------
# FX accessors
def fx_slot(unit, fx_idx, T):
    """slot = 23 + 6*unit + T[fxIdx]; fxIdx > 71 (unsigned) uses T = -1. No bounds check on unit."""
    t = T[fx_idx] if 0 <= (fx_idx & 0xffffffff) <= 71 else -1
    return 23 + 6 * s32(unit) + t


def fx_as_float(buf, unit, fx_idx, vbits, vct, T):
    slot = fx_slot(unit, fx_idx, T)
    val = EMPTY if f2i_trunc(vbits) == EMPTY else _norm_write(vbits)
    set_field(buf, slot, val); set_idx(buf, slot, fx_idx); set_vct(buf, slot, vct)


def fx_get_float(buf, unit, fx_idx, T):
    return _read_norm(get_field(buf, fx_slot(unit, fx_idx, T)))


def fx_as_index(buf, unit, fx_idx, i, b, vct, T, fx_ranges_w):
    """Only fxIdx with a range case (fx_ranges_w has (fxIdx, b)) write; others (incl. > 71) return untouched."""
    key = (fx_idx, 1 if b else 0)
    if not (0 <= fx_idx <= 71) or key not in fx_ranges_w: return
    i = s32(i)
    val = EMPTY if i == EMPTY else _norm_index(i, fx_ranges_w[key])
    slot = fx_slot(unit, fx_idx, T)
    set_field(buf, slot, val); set_idx(buf, slot, fx_idx); set_vct(buf, slot, vct)


def fx_get_index(buf, unit, fx_idx, b, T, fx_ranges_r):
    """EMPTY -> EMPTY; fxIdx without a range case (incl. > 71) returns the raw value field."""
    v = get_field(buf, fx_slot(unit, fx_idx, T))
    if v == EMPTY: return EMPTY
    key = (fx_idx, 1 if b else 0)
    if not (0 <= fx_idx <= 71) or key not in fx_ranges_r: return v
    return _denorm(v, fx_ranges_r[key])


# ---------------------------------------------------------------------------------------------------------------
# step matrix
def matrix_record_offset(track, step, max_steps=64):
    """In memory: tracks[track] + 152*step (one malloc'd array of max_steps records per track).
    Serialised 'Steps' blob (track-major, raw records): (track*max_steps + step)*152."""
    return (track * max_steps + step) * RECORD


def blob_size(n_tracks=16, max_steps=64): return n_tracks * max_steps * RECORD
