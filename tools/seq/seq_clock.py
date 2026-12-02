# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""seq_clock — clean re-implementation (our own code, no firmware bytes) of the 1.60 per-block musical clock that feeds the
Sequencer while playing (cycle 002, H002). Every arithmetic step follows the order of the 1.60 code so that IEEE doubles match
bit-exactly; addresses name the routine each step models.

Chain per audio block (pre ProcessorChain order, HTAS slot 55 @0x1bd8e8..0x1bd95c: ClockManager -> PlayHeadManager -> Sequencer):
  ClockManager::processBlock 0x1a5e28 (internal sync, mode +0xb8 = 4):
      tempo = *project_tempo ; +0xd0 = tempo ; bpm = Nudger::apply(tempo) 0x1a7140 = clamp(tempo +- nudge, 60, 220)
      FlexibleClockGenerator slot 9 -> SimpleClockGenerator::setBpm 0x1a54b0 (pending, applied on the next update)
  PlayHeadManager::processBlock 0x1a75f8 (n = buffer.getNumSamples()):
      old = clock.ppq  (or 0.0 and a pending clock reset on the 0 -> 1 transition of head 0)
      FlexibleClockGenerator::updatePlayHead(n) 0x1a444c -> SimpleClockGenerator::updatePlayHead(n) 0x1a5be4:
          bpm/1/bpm applied (0x1a5ae0); spb = ((1/bpm) * 60.0) * fs ; bps = 1.0 / spb ; ppq = n*bps + ppq   (accumulated)
      d = ppq - old  (d < 0 -> 0.0)
      head i (state s_i): s=1: start = end_prev, L = d ; s=0: start = 0, L = 0 ; s=2: start = end_prev, L = 0 ; s=3: start = 0, L = d
      end = start + L if start < 0 else fmod(start + L, len_i)          (0x1a7498 for i = 0; inline for i = 1..17)
      head 0 also: 16th index of start/end (+0x344/+0x348) and the 24-ppqn MIDI clock tick test.
"""
import math

DBL_MAX = 1.7976931348623157e+308
FS_GLOBAL = 44100.0          # .data 0xb70e40 initial value; copied into SimpleClockGenerator +0x20 on every update (0x1a5bc0)


def trunc_s32(x):
    return int(x)             # VCVT.S32.F64 rounds toward zero


class SimpleClock:
    """SimpleClockGenerator (vt 0x860be4, ctor 0x1a5818)."""
    def __init__(self, bpm=120.0, fs=FS_GLOBAL):
        self.fs = 44100.0                 # ctor +0x20
        self.fs_global = fs
        self.bpm = bpm                    # +0x28
        self.inv = 1.0 / bpm              # +0x30
        self.pending_bpm = None           # +0x38 / +0x40
        self.ppq = 0.0                    # +0x60
        self.pending_reset = None         # +0x68 / +0x70
        self.playing = True               # +0x72 (set by FlexibleClockGenerator ctor through slot 5)
        self.started = False              # +0x71

    def set_bpm(self, b):                 # slot 9 0x1a54b0
        if b >= 0:
            self.pending_bpm = b

    def reset(self):                      # slot 11 0x1a543c: pending position 0.0
        self.pending_reset = 0.0

    def update(self, n):                  # slot 19 0x1a5be4
        if self.fs == 0.0:
            return
        # 0x1a5ae0 (loop length / time signature / looping are constant here)
        if self.pending_reset is not None:
            self.ppq = self.pending_reset; self.pending_reset = None
        if self.pending_bpm is not None:
            b = self.pending_bpm; self.pending_bpm = None
            self.bpm = b
            self.inv = (1.0 / b) if b != 0.0 else 0.0
        self.fs = self.fs_global
        spb = (self.inv * 60.0) * self.fs
        bps = (1.0 / spb) if spb != 0.0 else 0.0
        if self.playing:
            if not self.started:
                self.ppq = 0.0; self.started = True
            else:
                x = float(n) * bps
                if x >= DBL_MAX - self.ppq:
                    self.ppq = DBL_MAX; self.playing = False
                else:
                    self.ppq = x + self.ppq
        return bps


class FlexClock:
    """FlexibleClockGenerator (vt 0x8608e4, ctor 0x1a4998) in internal mode: run flag +0x3a set by the PlayHeadManager ctor
    (FCG slot 5 via vt+0x14 @0x1a8434). While running, updatePlayHead(n) advances the inner clock by n; otherwise by 0."""
    def __init__(self, bpm=120.0, fs=FS_GLOBAL):
        self.inner = SimpleClock(bpm, fs)
        self.running = False
        self.ppq = 0.0                    # cached PlayHeadInfo copy (+0x50; ppq at +0x80)

    def update(self, n):
        self.inner.update(n if self.running else 0)
        self.ppq = self.inner.ppq

    def set_bpm(self, b): self.inner.set_bpm(b)
    def reset(self): self.inner.reset()


class Nudger:
    """Nudger (ctor 0x1a6e84; apply 0x1a7140): mode 0 = none, 1 = +nudge, -1 = -nudge; then clamp to [lo, hi]."""
    def __init__(self, nudge=5.0, lo=60.0, hi=220.0):
        self.nudge, self.lo, self.hi, self.mode = nudge, lo, hi, 0

    def apply(self, t):
        if self.mode == 1: t = t + self.nudge
        elif self.mode == -1: t = t - self.nudge
        if t < self.lo: return self.lo
        return self.hi if t > self.hi else t


def f32(x):
    """Round a Python float to IEEE single (vcvt.f32.f64 / the float argument of ClockManager slot 10)."""
    import struct
    return struct.unpack("<f", struct.pack("<f", x))[0]


TEMPO_LO, TEMPO_HI = 60.0, 220.0  # ClockManager +0xa0 / +0xa8: HTAS slot 55 ctor args @0x1bcefc / @0x1bcf0c (cycle 006)


def clamp_tempo(v, lo=TEMPO_LO, hi=TEMPO_HI):
    """The clamp of ClockManager slot 5 0x1a6a6c / slot 10 0x1a6af4 and of the pending apply 0x1a5fdc..0x1a6024:
    v < lo -> lo (bmi), else v <= hi -> v (vmovle), else hi."""
    if v < lo: return lo
    return v if v <= hi else hi


class ClockManagerModel:
    """ClockManager::processBlock 0x1a5e28, internal-sync path (mode 4), no reposition (+0xe8 = 0).
    Cycle 006 (H006): the tempo setter. ClockManager slot 5 setTempo(double) 0x1a6a6c / slot 10 setTempo(float) 0x1a6af4 store
    clamp(v, 60, 220) into the pending cell +0xe0 (ctor 0.0); the next processBlock, if pending > 0, writes clamp(pending) through
    +0xc0 into prj::ProjectData+0x50 'projectBpm' (here: self.tempo), clears pending, then runs the internal path below in the same
    call. self.tempo is the ProjectData+0x50 value; it may also be written directly (project load / copy, unclamped)."""
    def __init__(self, clock, tempo=120.0):
        self.clock, self.tempo, self.nudger = clock, tempo, Nudger()
        self.tempo_copy = 120.0           # +0xd0 (ctor 120.0)
        self.clock_bpm = 120.0            # +0xd8 / +0xc8 (ctor 120.0): Nudger::apply result
        self.pending = 0.0                # +0xe0 (ctor 0.0)

    def set_tempo(self, v):               # slot 5 0x1a6a6c (double)
        self.pending = clamp_tempo(v)

    def set_tempo_f32(self, v):           # slot 10 0x1a6af4 (float argument, widened by vcvt.f64.f32)
        self.pending = clamp_tempo(f32(v))

    def process(self):
        if self.pending > 0.0:            # 0x1a5ea8..0x1a5ebc / 0x1a5fdc..0x1a6030
            self.tempo = clamp_tempo(self.pending); self.pending = 0.0
        self.tempo_copy = self.tempo
        self.clock_bpm = self.nudger.apply(self.tempo)
        self.clock.set_bpm(self.clock_bpm)


class PlayHeadModel:
    """PlayHeadManager (vt 0x861314, ctor 0x1a8308, processBlock 0x1a75f8): 18 heads."""
    N = 18

    def __init__(self, clock):
        self.clock = clock
        clock.running = True              # ctor calls FCG slot 5
        self.start = [0.0] * self.N       # +0xa8 + 8i
        self.end = [0.0] * self.N         # +0x138 + 8i
        self.L = [0.0] * self.N           # +0x1c8 + 8i
        self.len = [4.0] * self.N         # +0x258 + 8i (ctor 4.0)
        self.state = [0] * self.N         # +0x2e8 + 4i
        self.repos = [0] * self.N         # +0x330 + i
        self.prev_state0 = 0              # +0xa0
        self.bar = 1                      # +0x34c
        self.idx_start = 0; self.idx_end = 0   # +0x344 / +0x348
        self.tick_count = 0               # +0x360 (mod 24)
        self.tick_latch = 0               # +0x364
        self.ticks = 0                    # MIDI clock sends (IMidiSysMsgSender slot 2 (1, 0))
        self.notes = []                   # (+0x348, offset) notifications to registered step listeners

    # --- slots -----------------------------------------------------------------------------------------
    def set_length(self, i, v):           # slot 2 0x1a8768
        if self.len[i] == v: return
        self.len[i] = v
        if i == 0: self._head0_end(notify=False)

    def set_state(self, i, s): self.state[i] = s          # slot 3 0x1a85f0
    def set_end(self, i, v): self.end[i] = v; self.repos[i] = 1    # slot 4 0x1a85fc

    # --- 0x1a7498 ----------------------------------------------------------------------------------------
    def _head0_end(self, notify, listeners=0):
        s, L = self.start[0], self.L[0]
        e = s + L if s < 0 else math.fmod(s + L, self.len[0])
        self.end[0] = e
        k4 = float(self.bar) * 4.0
        a = trunc_s32((k4 + s) * 4.0) - 16 * self.bar
        b = trunc_s32((k4 + e) * 4.0) - 16 * self.bar
        self.idx_start, self.idx_end = a, b
        if notify and a != b and listeners:
            fr = math.fmod(e, 0.25) / L
            off = trunc_s32((1.0 - fr) * 64.0)
            off = max(0, min(63, off))
            self.notes.append((b, off))

    # --- processBlock -------------------------------------------------------------------------------------
    def process(self, n):
        clk = self.clock
        if self.prev_state0 == 0 and self.state[0] == 1 and not self.repos[0]:
            clk.reset(); old = 0.0
        else:
            old = clk.ppq; self.repos[0] = 0
        self.prev_state0 = self.state[0]
        clk.update(n)
        d = clk.ppq - old
        if d != 0.0 and not d > 0.5 and d < 0.0:
            d = 0.0
        for i in range(self.N):
            st = self.state[i]
            if st == 2: s, L = self.end[i], 0.0
            elif st == 3: s, L = 0.0, d
            elif st == 0: s, L = 0.0, 0.0
            else: s, L = self.end[i], d
            self.start[i], self.L[i] = s, L
            if i == 0:
                if st == 0: self.tick_count = 0
                self._head0_end(notify=True)
                self._tick(s, L)
            else:
                self.end[i] = math.fmod(s + L, self.len[i])

    def _tick(self, s, L):
        if self.tick_latch:
            self.tick_latch = 0; return
        e24 = (s + L) * 24.0
        fe = e24 - float(trunc_s32(e24))
        if fe == 0.0: return
        s24 = s * 24.0
        fs_ = s24 - float(trunc_s32(s24))
        fire = fs_ == 0.0 or fe < fs_ or (not fs_ >= 0.0 and fe > 0.0)
        if fire:
            self.tick_latch = 1; self.ticks += 1
            self.tick_count = (self.tick_count + 1) % 24


class Chain:
    """ClockManager -> PlayHeadManager for one audio block (Sequencer reads head 0 afterwards)."""
    def __init__(self, tempo=120.0):
        self.clock = FlexClock()
        self.cm = ClockManagerModel(self.clock, tempo)
        self.phm = PlayHeadModel(self.clock)

    def block(self, n=64):
        self.cm.process()
        self.phm.process(n)
        p = self.phm
        return p.start[0], p.end[0], p.L[0]


# ---------------------------------------------------------------------------------------------------------------------
# Sequencer side of the block (state 1), as far as cycle 002 validated it (E4): which step times fall in the block range read
# from PlayHeadManager head 0, and their sample offset. Step-time law itself (index * 0.25 + nudge + swing) is H003-H005.
def in_block(pos, L, t, length):
    """Sequencer 0x1936dc with pos = head-0 start, L = Sequencer +0x258 (= head-0 L), length = Sequencer +0x230.
    Returns (hit, new_pos): if length < pos the code re-wraps pos in place (fmod) and reports no hit."""
    if length - pos < 0:
        return False, math.fmod(pos, length)
    if t < 0:
        return False, pos
    end = pos + L
    if not length <= end:                      # no wrap inside this block
        return (pos <= t and t < end), pos
    if pos <= t and length > t:                # wrap: [pos, length) or [0, end - length)
        return True, pos
    return t < end - length, pos


def delta(pos, t, length):
    """Sequencer 0x1937a0(&pos, &t, &length): distance from block start to the step, across the loop end."""
    return t + (length - pos) if pos > t else t - pos


def sample_offset(n, d, L):
    """processBlock 0x191e4c..0x191e88: clamp(trunc((double)n * d / L), 0, n - 1)."""
    o = trunc_s32((float(n) * d) / L)
    return 0 if o < 0 else min(o, n - 1)


class SeqChain(Chain):
    """Chain + the Sequencer's per-block PHM slot-2 call (setLength(0, steps * 0.25) @0x191314, after PHM processBlock)."""
    def __init__(self, tempo=120.0, steps=16):
        super().__init__(tempo)
        self.steps = steps

    def block(self, n=64):
        self.cm.process()
        self.phm.process(n)
        self.phm.set_length(0, float(self.steps) * 0.25)
        p = self.phm
        return p.start[0], p.end[0], p.L[0]
