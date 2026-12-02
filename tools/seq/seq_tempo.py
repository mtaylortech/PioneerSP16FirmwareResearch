# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""seq_tempo — clean re-implementation (our own code, no firmware bytes) of the 1.60 tempo inputs found in cycle 006 (H006):
the TapBPMDetector, the BPM/QUANTIZE popup encoder step, and the tempo values seen by the FX processors. Arithmetic follows the
order of the 1.60 code (float32 where the code uses s-registers) so results can be compared bit-exactly. Imports only struct and
seq_clock.

  TapBPMDetector (object 0x30 bytes, ctor 0x1a3ee0: +8 bpm = 120.0, +0x10 last tap ms, +0x18 mean interval ms (int64),
  +0x20 count, +0x24/+0x28/+0x2c listener array):
    tap 0x1a4188: now = juce::Time::currentTimeMillis() (0x639188, gettimeofday);
        if last != 0: d = now - last; d > 1500 -> reset (mean = 0, count = 0); 60 <= d <= 1500 -> interval(d); d < 60 ignored
        last = now
    interval 0x1a3fbc(x):
        count == 0: mean = x, count = 1, bpm = 60000.0 / x, notify
        else: dev = |x - mean|; dev == 0 -> nothing; dev >= 256 or dev*1000.0/mean > 167.0 -> reset (mean = 0, count = 0)
              else mean = (count*mean + x) / (count + 1) (int64, truncating), bpm = 60000.0 / mean, notify,
                   count += 1 while count <= 10 (so at most 11)
  listener (BpmQuantizePopupWidgetController slot 15 0x1ea544): setTempo_f32(clamp_f32(f32(bpm), 60, 220)) via ClockManager slot 10.

  BPM encoder step 0x1eb898(this, delta, apply=1) (called from slot 18 0x1eb998 when the sync mode is 4 = internal):
    cur = f32(ClockManager slot 11 getTempo())         # +0xd0, the ProjectData tempo copied in the last processBlock
    coarse (0x3041fc(...) == 0): s = f32(f32(delta) + cur); r = f32(trunc(f32(s*10 + 0.5)) / 10); r = floorf(r) if delta > 0 else ceilf(r)
    fine:                        s = f32(cur + f32(delta) * 0.1f); r = f32(trunc(f32(s*10 + 0.5)) / 10)
    then clamp to [60, 220] (float) twice (0x1eb8d0 and 0x1ebb14) -> ClockManager slot 10.
"""
import math, struct
import seq_clock
from seq_clock import f32

TAP_MIN_MS, TAP_MAX_MS = 60, 1500       # 0x1a4204 (#0x3c) / 0x1a41f0 (#0x5dc)
TAP_DEV_MS = 256                        # 0x1a4004 (#0x100)
TAP_DEV_PERMILLE = 167.0                # pool 0x1a4178 (compared after * 1000.0)
TAP_COUNT_CAP = 10                      # 0x1a4160 (count incremented while <= 10)
F_TENTH = f32(0.1)                      # pool 0x1eb98c (float 0.1)


class TapModel:
    def __init__(self):
        self.bpm = 120.0; self.last = 0; self.mean = 0; self.count = 0; self.notes = []

    def _interval(self, x):
        if self.count == 0:
            self.mean = x; self.count = 1; self.bpm = 60000.0 / float(x); self.notes.append(self.bpm); return
        dev = abs(x - self.mean)
        if dev == 0: return
        if dev >= TAP_DEV_MS or (float(dev) * 1000.0) / float(self.mean) > TAP_DEV_PERMILLE:
            self.mean = 0; self.count = 0; return
        num = self.count * self.mean + x
        q = abs(num) // (self.count + 1); self.mean = q if num >= 0 else -q      # __aeabi_ldivmod truncates
        self.bpm = 60000.0 / float(self.mean); self.notes.append(self.bpm)
        if self.count <= TAP_COUNT_CAP: self.count += 1

    def tap(self, now_ms):
        if self.last != 0:
            d = now_ms - self.last
            if d > TAP_MAX_MS: self.mean = 0; self.count = 0
            elif d >= TAP_MIN_MS: self._interval(d)
        self.last = now_ms


def clamp_f32(x, lo=60.0, hi=220.0):
    """Float clamp of the tap listener 0x1ea558..0x1ea580 / encoder 0x1eb8d0..0x1eb8f0: x > hi -> hi, else x <= lo -> lo."""
    if x > hi: return f32(hi)
    if x <= lo: return f32(lo)
    return x


def tap_to_request(bpm):
    """The float the tap listener passes to ClockManager slot 10."""
    return clamp_f32(f32(bpm))


def _cvt_s32(x):                         # vcvt.s32.f32: round toward zero, saturating
    if x != x: return 0
    return max(-2147483648, min(2147483647, int(x)))


def encoder_step(cur_d, delta, fine):
    """0x1eb898(this, delta, 1) result (float) given getTempo() = cur_d (double) and the fine/coarse state."""
    cur = f32(cur_d)
    if fine:
        s = f32(cur + f32(f32(float(delta)) * F_TENTH))           # vmla.f32 s16, s14, s15 (non-fused: product rounded, then sum)
        r = f32(float(_cvt_s32(f32(f32(s * 10.0) + 0.5))) / 10.0)
    else:
        s = f32(f32(float(delta)) + cur)
        r = f32(float(_cvt_s32(f32(f32(s * 10.0) + 0.5))) / 10.0)
        r = f32(math.floor(r)) if delta > 0 else f32(math.ceil(r))
    return clamp_f32(r)


def encoder_request(cur_d, delta, fine):
    """Slot 18 0x1ebb14..0x1ebb40: the float passed to ClockManager slot 10 (second clamp, same bounds)."""
    return clamp_f32(encoder_step(cur_d, delta, fine))


def fx_tempo(clock_bpm):
    """FxProcessorBase_getTempo 0x112a48: max(f32(provider vt+0x1c()), 0.5); the provider is the ClockManager (slot 7 0x1a6aac
    returns +0xd8 = the Nudger::apply result, i.e. seq_clock.ClockManagerModel.clock_bpm)."""
    x = f32(clock_bpm)
    return 0.5 if x < 0.5 else x
