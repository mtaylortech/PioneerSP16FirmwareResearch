# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""seq_steps — clean re-implementation (our own code, no firmware bytes) of how the 1.60 Sequencer turns programmed pattern
steps into dispatch events (cycle 003, H003). Built on seq_clock.py (the per-block clock / PlayHeadManager head 0, F008/F009).
Pure Python: it never reads emulator state; it is driven only by the same schedule (tempo, pattern, transport) as the rig.

Per audio block, in state 1 (playing), Sequencer::processBlock 0x191218 does (F011):
  PHM s2 setLength(0, PatternData+0x28 * 0.25) (0x191314) ; pos, end = head-0 range (s6) ; i = 16th index of pos (s10, +0x280)
  ; j = 16th index of end (s11, [sp+0x2c]) ; L = head-0 L (s7, +0x258)
  loop-start/metronome test 0x1936dc @0x1918a8 (only side effect modelled: pos := fmod(pos, len) if len < pos)
  collect 0x19386c(i, switch = +0x238) -> candidate StepData list (see collect())
  for each candidate, LAST to FIRST (0x191dbc..0x191de8):
      t = stepTime 0x19401c(sd, nudge = 1, swing = 1)
      hit = in-block 0x1936dc(&pos, &L, &t, &len)     ; len = Sequencer +0x230 (its own copy, see below)
      if hit: offset = clamp(trunc(n * delta 0x1937a0(pos, t, len) / L), 0, n - 1) -> processStep -> dispatch 0x199ae0
  tail 0x191690..0x19172c: if (j == 0 and i != 0) or +0x22c != PatternData+0x28:  +0x22c = PatternData+0x28,
      +0x230 = +0x22c * 0.25  (so the Sequencer's own step count / length lag the PHM length by one block after a change)
"""
import math
import seq_clock
from seq_clock import in_block, delta, sample_offset, trunc_s32

STEP_QN = 0.25                 # vmov.f64 d16, #0.25 @0x19401c (immediate, no field)
NUDGE_QN = 1.0 / 192.0         # pool double @0x194118 (= 0.005208333333333333)
EMPTY_LOCK = -32768            # getAsIndex 0x3533bc "empty" sentinel (cmn r0, #0x8000 @0x1940a8)
SWING_PEAK = 1.0 / 12.0        # pool double @0x1a8a38
SWING_SCALE = 100.0            # pool double @0x1a8a30


SWING_MIN, SWING_MAX, SWING_DEFAULT = 0, 100, 0   # Swing::setSwing 0x1a8a50 clamp; ProjectData swingRate default 0x34ee20


def clamp_swing(v):
    """Swing::setSwing 0x1a8a50 (ISwing slot 3; cycle 004): v < 0 -> 0, v > 100 -> 100 (each with a log line), else v; the
    result is stored as the int prj::ProjectData+0x48 ('swingRate'), the value **(Swing+4) that swing_offset() scales by."""
    return SWING_MIN if v < SWING_MIN else (SWING_MAX if v > SWING_MAX else v)


def swing_offset(t, amount):
    """Swing slot 4 0x1a8968(t): f = t - trunc(t); triangle w(f) with period 0.5 QN, peak 1/12 QN at f = 0.25 / 0.75;
    returns (amount / 100.0) * w, amount = **(Swing + 4) (int)."""
    f = t - float(trunc_s32(t))
    if not f > 0.25:
        w = f / 3.0
    elif not f > 0.5:
        w = (-(f - 0.25)) / 3.0 + SWING_PEAK
    elif not f > 0.75:
        w = (f - 0.5) / 3.0
    elif not f > 1.0:
        w = (-(f - 0.75)) / 3.0 + SWING_PEAK
    else:                                   # unreachable for |t| < 2^31 (assert path 0x1a8a18)
        raise ValueError("swing fraction > 1")
    return (float(amount) / SWING_SCALE) * w


def step_time(step, lock10=EMPTY_LOCK, track_nudge=0, seq_len=4.0, swing_amount=0, nudge_flag=True, swing_flag=True,
              has_swing=True):
    """Sequencer::stepTime 0x19401c(this, sd, r2 = nudge_flag, r3 = swing_flag)."""
    t = float(step) * STEP_QN                                   # 0x194040 / 0x194044 (sd + 4 = step field)
    if nudge_flag:
        v = lock10 if lock10 != EMPTY_LOCK else track_nudge    # lock 10, else SequencerData(+0x178 + 4*track) + 0x2c
        t = t + float(v) * NUDGE_QN                            # vmla.f64 (not fused) @0x1940c0
    if step == 0 and t < 0.0:
        t = t + seq_len                                        # vaddmi @0x194060, seq_len = Sequencer +0x230
    if swing_flag and has_swing:
        t = t + swing_offset(t, swing_amount)                  # Swing vt+0x10 @0x194084, vadd @0x19408c
    return t


def candidate_indices(i, end, N, switch=False):
    """collect 0x19386c: the three candidate step indices [first (+0x28), second (+0x2c), third (+0x30)], -1 = none."""
    if N == 1: return [0, -1, -1]                               # 0x193d08
    if N == 2: return [0, 1, -1]                                # 0x193d1c
    if N == 3: return [0, 1, 2]                                 # 0x1939e4
    i = max(i, 0)                                               # bic r8, r8, r8, asr #31
    f = math.fmod(end * 4.0, 1.0)                               # PHM s9 end; fmod @0x193934
    if f < 0.5:                                                 # bpl 0x193d34 otherwise
        a = i - 1 if i != 0 else N - 1
        b = i
        if switch: c = 0
        else:
            c = i + 1
            if N <= c: c = 0
    else:
        a = i
        if switch: b, c = 0, 1                                  # 0x193e20
        else:
            b = i + 1
            if N <= b: b = 0
            c = 0 if b == N - 1 else b + 1
    return [a, b, c]


def collect(i, end, N, programmed, ntracks=16, ignore=(), switch=False):
    """Candidate list in the order collect builds it: tracks ascending; per track third, second, first (each if != -1, the
    track's byte +0x21b+t is 0 and StepData_isProgrammed 0x351128 = track != -127 and step != -126)."""
    a, b, c = candidate_indices(i, end, N, switch)
    out = []
    for t in range(ntracks):
        if t in ignore: continue
        for idx in (c, b, a):
            if idx != -1 and programmed(t, idx):
                out.append((t, idx))
    return out


NUDGE_UI_MIN, NUDGE_UI_MAX, NUDGE_DEFAULT = -47, 47, 0
# Cycle 005 (H005): the 'offset' (nudge) range the code reports is juce::Range(-47, 48) (0x34ff50: ISequenceParameter slot 5
# 0x19e1c8 for param 10, and the UI range dispatcher 0x304554 case 6, which uses end - 1 as the inclusive maximum); default 0
# (0x34ff68 via the descriptor reset 0x366800). Neither setter clamps: setAsIndex 0x351814 stores any 22-bit value and
# ISequenceParameter slot 2 0x19dd84 stores the int as is, and step_time() applies whatever value it gets.


def window_fires(s, i, f, N):
    """Closed form of collect 0x19386c's window for N >= 4 (cycle 005, SC2): is step index s a candidate in a block whose
    start has 16th index i (max(i, 0)) and whose end has f = fmod(4 * end, 1.0)? f < 0.5: {i-1, i, i+1} mod N, else
    {i, i+1, i+2} mod N."""
    k = (s - max(i, 0)) % N
    return k in ((N - 1, 0, 1) if f < 0.5 else (0, 1, 2))


class SeqStepsModel:
    """Clock (seq_clock) + the Sequencer step path. pattern: {(track, idx): (step_field, type, lock10)};
    track_nudge: {track: int} (the current SequencerData+0x2c 'offset' of each track), or a function k -> {track: int} giving
    the values seen by block k (cycle 005: ISequenceParameter slot 2 stores directly, so a set between blocks k-1 and k is
    read by block k); swing_amount: int, or a function k -> int giving the ProjectData+0x48 value seen by block k
    (cycle 004: a setSwing between blocks k-1 and k is read by block k); steps(k) -> PatternData+0x28 for block k."""
    def __init__(self, tempo=120.0, steps=16, pattern=None, track_nudge=None, swing_amount=0, n=64, ntracks=16, ignore=()):
        self.steps_fn = steps if callable(steps) else (lambda k, s=steps: s)
        self.ch = seq_clock.Chain(tempo=tempo)
        self.pattern = pattern or {}
        self.track_nudge = track_nudge or {}
        self.tn_fn = track_nudge if callable(track_nudge) else (lambda k, d=self.track_nudge: d)
        self.swing_amount = swing_amount
        self.swing_fn = swing_amount if callable(swing_amount) else (lambda k, a=swing_amount: a)
        self.n, self.ntracks, self.ignore = n, ntracks, set(ignore)
        s0 = self.steps_fn(0)
        self.seq_N = s0                                   # +0x22c (prepareToPlay 0x1911b8)
        self.seq_len = float(s0) * STEP_QN                # +0x230 (prepareToPlay 0x1911dc)
        self.ch.phm.set_length(0, self.seq_len)           # nothing visible before the first Sequencer block
        self.k = -1
        self.playing = False

    def start(self):
        self.ch.phm.set_state(0, 1); self.playing = True

    def set_end(self, v):
        self.ch.phm.set_end(0, v)

    def programmed(self, t, idx):
        return (t, idx) in self.pattern

    def block(self, tempo=None):
        """Returns (range, candidates [(track, idx, t)], events [(track, step, type, offset, delta, raw)])."""
        self.k += 1
        ch = self.ch
        if tempo is not None: ch.cm.tempo = tempo
        ch.cm.process(); ch.phm.process(self.n)
        pd = self.steps_fn(self.k)
        ch.phm.set_length(0, float(pd) * STEP_QN)         # 0x191314 (after PHM processBlock)
        p = ch.phm
        pos, end, L = p.start[0], p.end[0], p.L[0]
        i, j = p.idx_start, p.idx_end
        cands, ev = [], []
        if self.playing:
            if self.seq_len - pos < 0:                    # first in-block call of the block (metronome test) re-wraps pos
                pos = math.fmod(pos, self.seq_len)
            cl = collect(i, end, self.seq_N, self.programmed, self.ntracks, self.ignore)
            amt = self.swing_fn(self.k)
            tn = self.tn_fn(self.k)
            for (t, idx) in reversed(cl):
                stp, typ, lock10 = self.pattern[(t, idx)]
                tt = step_time(stp, lock10, tn.get(t, 0), self.seq_len, amt)
                cands.append((t, idx, tt))
                hit, pos = in_block(pos, L, tt, self.seq_len)
                if hit:
                    d = delta(pos, tt, self.seq_len)
                    raw = trunc_s32((float(self.n) * d) / L)
                    ev.append((t, stp, typ, sample_offset(self.n, d, L), d, raw))
        if (j == 0 and i != 0) or self.seq_N != pd:      # tail 0x191690 / 0x19171c
            self.seq_N = pd; self.seq_len = float(pd) * STEP_QN
        return (p.start[0], end, L, i, j), cands, ev
