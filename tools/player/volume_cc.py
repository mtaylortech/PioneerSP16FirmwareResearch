"""Model (own code, no firmware bytes): MIDI CC 7 (VOLUME) and CC 26 (VELOCITY) gain laws of the SP-16 1.60 app (A-H018).

CC 7  : MIDI-in CC table entry 7 (0x145250) -> TrackUnit ITrackMixer::setVolume 0x1c8988 -> TrackParam TU+0x120 (+4 value,
        +0x10 sample offset 0) -> TrackUnit::processBlock 0x1ca58c -> VolumeFader (TU+0x134) slot 13 0xe9e48 = table
        0x83e050[index] (128 x f32) -> GainSmoother 0xe895c / 0xe89f0: 100-sample linear ramp, then a plain multiply.
CC 26 : MIDI-in CC table entry 26 (0x145014) -> PlayerParameterManager (PPM+0x10 interface) slot 5 0x1582ac ->
        AmpEnvelopeData +0x40 (volumeIndex) -> used at the next trigger (PU+0x19c, A-F059) -> Amplifier law 0x3492f8 (A-F056),
        latched per trigger (A-F060). The voice part is tools/player/volume.py (A-F061); this file adds the scaling and the fader.
Both CC handlers scale value v (0..127) as lo + ((hi - 1 - lo) * v) / 127 (C signed division) with the receiver's range;
both ranges are {0, 128}, so the stored value is v.
"""
import math, struct

TABLE_VA = 0x83E050
N_ENTRIES = 128
RAMP_LEN = 100                     # VolumeFader GainSmoother length (Volume ctor 0xe9d28 arg, F096)
LOW_DB = (-54.0, -50.0, -48.0, -46.0, -45.0, -44.0, -43.0, -42.0, -41.0)     # indices 1..9


def f32(x): return struct.unpack("<f", struct.pack("<f", x))[0]
def u32(x): return struct.unpack("<I", struct.pack("<f", x))[0]


def f32_sat(x):
    """f32 rounding that maps out-of-range / NaN doubles to inf / NaN instead of raising (planted-error helper)."""
    if x != x: return float("nan")
    if abs(x) > 3.4028235677973366e38: return math.copysign(float("inf"), x)
    return f32(x)


def table_from_app(read_bytes):
    """read_bytes(va, n) -> bytes. 128 little-endian f32 entries at 0x83e050 (index = TrackParam value)."""
    return list(struct.unpack("<128f", read_bytes(TABLE_VA, 4 * N_ENTRIES)))


def table_formula():
    """Closed form of the 128 entries (F096): 0 -> 0; 1..9 -> fixed dB; 10..100 -> (i/100)^2; 101..127 -> 2^(ln(i/100)/ln 1.27).
    Host-libm dependent in the last bit in principle; the check compares it with the app's table bit for bit."""
    t = [0.0] * N_ENTRIES
    for i in range(1, 10): t[i] = f32(10.0 ** (LOW_DB[i - 1] / 20.0))
    for i in range(10, 101): t[i] = f32((i / 100.0) ** 2)
    for i in range(101, 128): t[i] = f32(2.0 ** (math.log(i / 100.0) / math.log(1.27)))
    return t


def cc_scale(v, lo=0, hi=128):
    """CC handler scaling (0x1452d0..0x145308 / 0x145084..0x1450b8): lo + trunc(((hi-1-lo) * v) / 127)."""
    p = (hi - 1 - lo) * v
    q = abs(p) // 127
    return lo + (q if p >= 0 else -q)


def param_clamp(x, lo=0, hi=127):
    """TrackUnit::setVolume 0x1c8988 on the audio thread: TrackParam +4 = clamp(x, +0x1c, +0x20)."""
    return lo if x < lo else hi if x > hi else x


class GainSmoother:
    """GainSmoother 0xe8900 (ctor) / 0xe895c (setTarget) / 0xe89f0 (applyStereo), f32 arithmetic, gain used then stepped."""
    def __init__(self, length=RAMP_LEN, gain=1.0):
        self.inv = f32(1.0 / length) if length > 0 else 1.0
        self.length = length if length > 0 else 1
        self.target = f32(gain); self.cur = f32(gain); self.step = 0.0
        self.left = 0; self.wait = 0; self.mode = 0          # 0 steady, 1 ramping, 2 waiting for the sample offset

    def set_target(self, g, offset=0):
        g = f32(g)
        if g == self.target: return
        self.step = f32(f32(g - self.cur) * self.inv)
        self.target = g; self.left = self.length; self.wait = offset
        self.mode = 2 if offset > 0 else 1

    def apply(self, xs):
        out = []; k = 0; n = len(xs)
        while k < n:
            if self.mode == 2:
                m = min(self.wait, n - k)
                out += [f32(x * self.cur) for x in xs[k:k + m]]; k += m; self.wait -= m
                if self.wait == 0: self.mode = 1
            elif self.mode == 1:
                m = min(self.left, n - k)
                for x in xs[k:k + m]:
                    out.append(f32(x * self.cur)); self.cur = f32(self.cur + self.step)
                k += m; self.left -= m
                if self.left == 0: self.cur = self.target; self.step = 0.0; self.mode = 0
            else:
                out += [f32(x * self.cur) for x in xs[k:]]; k = n
        return out


class Fader:
    """VolumeFader on the main pair: index from TrackParam at block start (offset +0x10), gain = table[index], one smoother for L and R."""
    def __init__(self, table, index=100, plant=None):
        self.table = table; self.plant = plant; self.index = index
        self.sm = GainSmoother(RAMP_LEN, self.gain(index))

    def gain(self, i):
        if self.plant == "a": return self.plant_vel(i)
        if self.plant == "b": i = min(i + 1, N_ENTRIES - 1)
        if self.plant == "c": return self.plant_f64(i)
        return self.table[i]

    plant_vel = None        # set by the check for plant (a): the Amplifier law 0x3492f8 instead of the table
    plant_f64 = None        # set by the check for plant (c): entries read as f64 instead of f32

    def cc7(self, v, lo=0, hi=128, plo=0, phi=127):
        self.index = param_clamp(cc_scale(v, lo, hi), plo, phi)

    def process(self, L, R, offset=0):
        self.sm.set_target(self.gain(self.index), offset)
        # applyStereo uses one gain sequence for both channels
        st = (self.sm.cur, self.sm.step, self.sm.left, self.sm.wait, self.sm.mode, self.sm.target)
        oL = self.sm.apply(L)
        self.sm.cur, self.sm.step, self.sm.left, self.sm.wait, self.sm.mode, self.sm.target = st
        oR = self.sm.apply(R)
        return oL, oR


def db(a, b):
    return 20.0 * math.log10(a / b) if a > 0 and b > 0 else float("-inf")
