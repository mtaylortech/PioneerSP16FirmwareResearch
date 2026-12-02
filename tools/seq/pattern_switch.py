# SP-16 firmware research, tools/seq. Own code (MIT, see LICENSE at the repository root); contains no firmware bytes.
"""pattern_switch — clean re-implementation (our own code, no firmware bytes) of how the 1.60 app switches scene/pattern while
playing and advances arrangement sections (cycle 010, H010). Built on seq_clock.py (clock + PlayHeadManager, F008/F009) and
seq_steps.py (Sequencer step path, F010-F025). Pure Python: it never reads emulator state.

Objects and the code they stand for (all 1.60 addresses):
  cells           prj::ProjectData+0x64 sceneIndex / +0x68 patternIndex. The Sequencer plays scenes[scene].patterns[pattern]
                  (Sequencer +0x1b8 -> ScenePatternDataSet+0x78 array [patternIndex] -> SceneSwitchable<PatternData> whose
                  index cell is sceneIndex; 17 slots = 16 scenes + 1 dummy via the +0x50 map).
  Switcher        ScenePatternSwitcher (ctor 0x18b8bc): pending +0x14/+0x18, switchable +0x1c, Synchronizer +0x20.
                  slot 9 0x18bd94 switchSceneAndPattern(s, p, quantised); slot 10 0x18bd20 ...Immediately; switchSync 0x18bbb8;
                  pollPending 0x18c058 (from ScenePatternManager processBlock 0x189384).
  Synchronizer    (new 0x14 in 0x18b974): +4 -> Fraction<u16> ProjectData+0x58 patternQuantizeUnit, +8 playing, +9 latch,
                  +0xc offset, +0x10 enabled. Step listener slot 2 0x18c1cc, transport listener slot 3 0x18c198.
  SectionSeq      SectionSequencer step listener 0x18ed5c, transport listener 0x18eea0, selectSection 0x18e9e0, processBlock
                  0x18c78c. Section record (8 B, ArrangementData+0x24, count +0x2c): u8 scene, u8 pattern, u8 repeat, pad, f32 bpm.
  Sequencer       processBlock 0x191218 with the +0x238 switch flag (set by IScenePatternSwitchListener slots 0x196320/0x196340).

Order inside one audio block (pre chain, F007): ClockManager -> PlayHeadManager (head-0 16th crossing -> step listeners, last
registered first: Synchronizer, then SectionSequencer) -> SectionSequencer processBlock -> ScenePatternManager processBlock
(pollPending) -> Sequencer processBlock.
"""
import math
import seq_clock
import seq_steps
from seq_steps import STEP_QN, collect, step_time
from seq_clock import in_block, delta, sample_offset, trunc_s32

# BasicParamSpec fraction table (static init 0x6cf98..0x6d00c, table 0xf62068; fractionToIndex 0x34ea54 / indexToFraction 0x34e9f8)
QUANT_FRACTIONS = [(1, 4), (1, 1), (4, 1), (16, 1), (0, 1)]   # (u16 at +0, u16 at +2) of patternQuantizeUnit
QUANT_DEFAULT = 3                                             # 0x34e9f0 returns 3
NUM_SCENES, NUM_PATTERNS = 16, 16                             # AudioSystem config +8 / +0x10 (built @0x5713fc)


def quant_latches(unit, idx):
    """Synchronizer step listener 0x18c1cc: jump table on fractionToIndex(*(+4)). Returns True if this 16th crossing (PHM end
    16th index idx, 0x1a7498) sets the latch +9."""
    if unit in (0, 4): return True                 # 0x18c224
    if unit == 1: return (idx & 3) == 0            # tst r5, #3 @0x18c240
    if unit == 2: return (idx & 0xf) == 0          # tst r5, #0xf @0x18c234
    if unit == 3: return idx == 0                  # cmp r5, #0 @0x18c21c
    return False                                   # > 4: default branch, nothing stored


def u32(v): return v & 0xffffffff


class Synchronizer:
    def __init__(self, unit=QUANT_DEFAULT, playing=False):
        self.unit, self.playing, self.latch, self.off, self.enabled = unit, playing, 0, 0, 1

    def on_step(self, idx, off):                   # slot 2 0x18c1cc
        if not self.enabled: return
        if self.unit > 4: return
        if quant_latches(self.unit, idx): self.latch = 1
        self.off = off

    def on_transport(self, old, new):              # slot 3 0x18c198
        self.playing = 1 if new == 1 else 0


class SwitchModel:
    """patterns: {(scene, pattern): (N, {(track, idx): (step, type, lock10)})} (missing keys = empty 16-step patterns);
    arrangement: list of (scene, pattern, repeat, bpm) or None; play_arr = ProjectData+0x45 bPlayArrangement."""
    def __init__(self, tempo=120.0, patterns=None, unit=QUANT_DEFAULT, scene=0, pattern=0, n=64, ntracks=16,
                 arrangement=None, play_arr=False, with_ss=True):
        self.ch = seq_clock.Chain(tempo=tempo)
        ph = self.ch.phm
        _orig = ph._head0_end                          # PHM step-listener list is non-empty (SectionSequencer + Synchronizer)
        ph._head0_end = lambda notify, listeners=0, _o=_orig: _o(notify, 2)
        self.patterns = patterns or {}
        self.n, self.ntracks = n, ntracks
        self.scene, self.pattern = scene, pattern
        self.pending = (-1, -1)
        self.switchable = 1
        self.sync = Synchronizer(unit)
        self.arr = list(arrangement or [])
        self.play_arr = play_arr
        self.with_ss = with_ss
        self.ss_cur, self.ss_jump, self.ss_b4, self.ss_rep = 0, -1, -1, 1     # SS +0xb8 / +0xbc / +0xb4 / +0xc0 (ctor)
        self.ss_prev = -1                                                   # static 0xb78e68 (.data initial -1)
        self.flag = 0                                                       # Sequencer +0x238
        self.state = 0                                                      # Sequencer +0x23c
        N0 = self.N_of(scene, pattern)
        self.seq_N, self.seq_len = N0, float(N0) * STEP_QN                  # prepareToPlay
        self.ch.phm.set_length(0, self.seq_len)
        self.k = -1
        self.log = []                                                       # (block, what, ...)

    # ---- data ---------------------------------------------------------------------------------------------
    def N_of(self, s, p): return self.patterns.get((s, p), (16, {}))[0]
    def pat_of(self, s, p): return self.patterns.get((s, p), (16, {}))[1]

    # ---- switcher -----------------------------------------------------------------------------------------
    def _notify_switch(self, cs, cp, ns, np_):
        if ns == cs:                                   # listeners vt+0x14: Sequencer 0x196340 (old p, new p)
            if cp != np_: self.flag = 1
        else:                                          # listeners vt+0xc: Sequencer 0x196320, SectionSequencer 0x18f1e0 (bpm only)
            if (cs, cp) != (ns, np_): self.flag = 1

    def switch_sync(self, cs, cp, ns, np_):           # 0x18bbb8
        if self.switchable:
            if ns == -1: ns = cs
            if np_ == -1: np_ = cp
            if u32(ns) < NUM_SCENES and u32(np_) < NUM_PATTERNS:
                self.scene, self.pattern = ns, np_
                self.log.append((self.k, "switch", (cs, cp), (ns, np_)))
                self._notify_switch(cs, cp, ns, np_)
        self.pending = (-1, -1)

    def slot10(self, s, p):                            # 0x18bd20 switchSceneAndPatternImmediately
        if u32(s) < NUM_SCENES and u32(p) < NUM_PATTERNS:
            self.switch_sync(self.scene, self.pattern, s, p)

    def slot9(self, s, p, quantised):                  # 0x18bd94 on the audio thread (thread box bound, same thread)
        if not (u32(s) < NUM_SCENES and u32(p) < NUM_PATTERNS): return
        if not quantised:
            self.switch_sync(self.scene, self.pattern, s, p); return
        if s == -1: s = self.scene
        if p == -1: p = self.pattern
        if u32(s) < NUM_SCENES and u32(p) < NUM_PATTERNS:
            self.pending = (s, p)

    def set_unit(self, u): self.sync.unit = u          # switcher slot 4 0x18af0c -> *(Synchronizer+4) = fraction(u)

    def poll(self):                                    # 0x18c058
        sy = self.sync
        release = (not sy.enabled) or (not sy.playing) or sy.unit == 4 or sy.latch
        sy.latch, sy.off = 0, 0
        if not self.switchable:
            self.pending = (-1, -1); return
        if not release: return
        ps, pp = self.pending
        if ps == -1 and pp == -1: return
        self.slot10(ps, pp)

    # ---- section sequencer ----------------------------------------------------------------------------------
    def select_section(self, i):                       # 0x18e9e0
        self.ss_cur = i
        sc, pt, rep, bpm = self.arr[i]
        self.slot10(sc, pt)
        self.ss_rep = rep & 0xff
        self.log.append((self.k, "section", i))
        if self.ss_b4 != -1: self.ss_b4 = -1

    def ss_on_step(self, idx):                         # 0x18ed5c
        if idx != 0:
            self.ss_prev = idx; return
        if self.state != 1:
            self.ss_prev = 0; return
        if self.ss_prev == -1:
            self.ss_prev = 0; return                   # [SS+0xa4] vt+8 (2|3, 0) only
        if not self.play_arr:
            self.ss_prev = 0; return
        n = len(self.arr)
        if self.ss_cur == n - 1:
            self.ss_rep = (self.ss_rep - 1) & 0xff
            if self.ss_rep != 0:
                self.ss_prev = 0; return
            if self.ss_jump >= 0:
                self.select_section(self.ss_jump); self.ss_prev = 0; self.ss_jump = -1; return
            self.log.append((self.k, "arrangement end -> stop"))
            self.stop()                                # transport slot 4 0x1983a8 -> stop body 0x198558
            self.ss_prev = 0; return
        self.ss_rep = (self.ss_rep - 1) & 0xff
        if self.ss_jump >= 0:
            self.select_section(self.ss_jump); self.ss_prev = 0; self.ss_jump = -1; return
        if self.ss_rep == 0:
            self.select_section(self.ss_cur + 1)
        self.ss_prev = 0

    def ss_on_transport(self, old, new):               # 0x18eea0 (section / pattern part; bpm and [SS+0xa4] calls not modelled)
        if not self.play_arr: return
        if new == 1:
            if len(self.arr) == 0:
                self.stop(); return
            self.select_section(self.ss_b4 if self.ss_b4 != -1 else self.ss_cur)
        elif new == 2:
            pass
        else:
            self.ss_b4 = 0
            self.select_section(0)

    # ---- transport (Sequencer ISequencerTransport) ----------------------------------------------------------
    def _transport_notify(self, old, new):             # listener list +0x90: SectionSequencer, then Synchronizer (loop order)
        self.sync.on_transport(old, new)
        if self.with_ss: self.ss_on_transport(old, new)

    def start(self):                                   # slot 3 0x19818c with arg 0, from state 0 or 2
        old = self.state
        self.state = 1
        self.ch.phm.set_state(0, 1)
        self._transport_notify(old, 1)

    def stop(self):                                    # stop body 0x198558
        old = self.state
        self.state = 0
        self.ch.phm.set_state(0, 0)
        self.ch.phm.set_end(0, 0.0)
        self._transport_notify(old, 0)

    # ---- one audio block ------------------------------------------------------------------------------------
    def block(self):
        self.k += 1
        ch = self.ch
        ch.cm.process()
        nn = len(ch.phm.notes)
        ch.phm.process(self.n)                         # listeners exist (count > 0): notes appended on 16th crossings
        for (idx, off) in ch.phm.notes[nn:]:
            self.log.append((self.k, "step16", idx, off))
            self.sync.on_step(idx, off)                # registered last -> called first (0x1a75a4 loop runs last -> first)
            if self.with_ss: self.ss_on_step(idx)
        if self.with_ss and self.arr and self.ss_cur >= len(self.arr):
            self.ss_cur = 0                            # SS processBlock 0x18c78c
        self.poll()                                    # SPM processBlock 0x189384
        # ---- Sequencer processBlock 0x191218
        s, p = self.scene, self.pattern
        N_pd = self.N_of(s, p)
        pat = self.pat_of(s, p)
        ph = ch.phm
        ph.set_length(0, float(N_pd) * STEP_QN)       # 0x191314
        pos = ph.start[0]
        switched = self.flag
        if self.flag:
            ph.set_end(0, 0.0)                         # 0x1917cc PHM s4 (0, 0.0)
        end, L = ph.end[0], ph.L[0]
        i, j = ph.idx_start, ph.idx_end
        ev = []
        if self.state == 1:
            if self.seq_len - pos < 0:
                pos = math.fmod(pos, self.seq_len)
            cl = collect(i, end, self.seq_N, lambda t, x: (t, x) in pat, self.ntracks, (), switch=bool(self.flag))
            for (t, idx) in reversed(cl):
                stp, typ, lock10 = pat[(t, idx)]
                tt = step_time(stp, lock10, 0, self.seq_len, 0)
                hit, pos = in_block(pos, L, tt, self.seq_len)
                if hit:
                    d = delta(pos, tt, self.seq_len)
                    ev.append(((s, p), t, idx, stp, typ, sample_offset(self.n, d, L)))
        if (j == 0 and i != 0) or self.seq_N != N_pd:
            self.seq_N = N_pd; self.seq_len = float(N_pd) * STEP_QN
        self.flag = 0
        return dict(k=self.k, start=ph.start[0], end=ph.end[0], L=L, cells=(s, p), switched=switched, events=ev)
