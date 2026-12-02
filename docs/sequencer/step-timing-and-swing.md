# Step timing and swing

Part of [Sequencer in firmware 1.60](README.md). Findings S-F012–S-F020 in the
[sequencer findings ledger](../../research-notes/S-sequencer/findings-ledger.md), with S-F008–S-F011
([clock-and-transport.md](clock-and-transport.md)) and effects finding E-F195
([effects ledger](../../research-notes/F-effects/findings-ledger.md)) for the surroundings.
Model: [tools/seq/seq_steps.py](../../tools/seq/seq_steps.py) (uses
[tools/seq/seq_clock.py](../../tools/seq/seq_clock.py)).

Scope: `EP085_Main_R` 1.60, 12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`.
Every address below is for this file only. See [DISCLAIMER.md](../../DISCLAIMER.md).

## Summary

This page covers how the 1.60 sequencer turns a programmed step into a time, how swing moves
that time, where the pattern length and the swing amount come from, and the exact sample at which
each step is dispatched.

The main results:

- **Step time = step index × 0.25 QN.** The 0.25 is an immediate constant in the code. There is no
  per-pattern or per-track step length or scale on this path (S-F012). A nudge and the swing term
  are added to it.
- **Swing is a triangle in the position within the beat.** It peaks at the off-beat 16ths and is
  zero on the 8ths. At amount a (0…100), an un-nudged odd 16th is delayed by (a/100)/12 QN; at 100
  that is one third of a 16th, a 2:1 shuffle (S-F013, S-F018).
- **The swing amount is one value per project** (`prj::ProjectData`+0x48, property `swingRate`),
  range 0…100, default 0. There is no per-pattern, per-track or per-scene swing and no track
  opt-out (S-F017, S-F018).
- **The pattern length is one value per pattern**, 4…64 steps, default 16, shared by all 16
  tracks (S-F016).
- A pure-Python model, [seq_steps.py](../../tools/seq/seq_steps.py), predicts **every dispatch**
  (block, track, step, type, sample offset) of the real 1.60 `Sequencer::processBlock` run in a
  single-function emulator: 11,845 + 3,233 events without swing variation (S-F014) and 9,501 + 2,892
  events with swing (S-F019), 0 mismatches.
- Swing and its changes take effect in the next block. A change during play can make an odd step
  fire twice or not at all in that pass (S-F019). Swing also moves each retrigger repeat (S-F020).

Nothing here was measured on a physical SP-16. "Bit-exact" means bit-exact to the 1.60 routines
run in emulation; see [README.md](README.md#how-the-sequencer-was-validated).

## Where it sits

Every block, `Sequencer::processBlock` (`0x191218`) collects up to three candidate steps per track
around the play head, computes each candidate's time, and tests whether that time falls inside the
current block ([clock-and-transport.md](clock-and-transport.md#selecting-the-steps-of-a-block-s-f010)).
The time comes from **`Sequencer_stepTime`** `0x19401c`. It has exactly four direct callers and no
stored pointer (S-F012):

| Caller | Path | Nudge | Swing |
|---|---|---|---|
| `0x191e04` | pattern candidates | yes | yes |
| `0x1919cc` | pending realtime list | yes | yes |
| `0x191cf8` | pending merge | yes | yes |
| `0x194678` (in `processStep`) | retrigger record time | yes | **no** (but see [S-F020](#swing-on-retrigger-repeats-s-f020)) |

The swing term is computed by the `Swing` object (vptr `0x861564`, class `5Swing : 6ISwing`) that
the Sequencer keeps at +0x1c8 (S-F017).

## The step time law (S-F012)

`Sequencer_stepTime(this, StepData* sd, nudgeFlag, swingFlag)` returns a double in QN. In the order
the code evaluates it:

1. t = sd.step × 0.25. `sd.step` is the step field of the `StepData` header (+4), **not** the slot
   the record is stored in. The 0.25 is an immediate in the instruction stream, not a field.
2. If nudgeFlag: v = lock 10 of the step if it is not empty, otherwise the track's default nudge
   (`SequencerData`+0x2c, reached through Sequencer+0x178 + 4·track). Then
   t = t + v · (1/192). The multiply-add is two roundings, not fused.
3. If sd.step == 0 and t < 0: t = t + len, with len = Sequencer+0x230 (pattern length in QN). Only
   step 0 wraps.
4. If swingFlag and the Sequencer has a `Swing` object (+0x1c8 ≠ 0): t = t + Swing_s4(t).

```math
t = 0.25\,s \;+\; \tfrac{v}{192} \;[+\,len\ \text{if}\ s=0,\ t<0] \;+\; \mathrm{swing}(t)
```

The nudge (lock 10, the track default and their limits) is described on [nudge.md](nudge.md)
(S-F021–S-F025). The step's time is in QN, so it does not depend on the tempo; the tempo only changes
how many QN a block covers.

**No step length or scale input.** There is no pattern or track step length, scale or resolution
on this path. The only scale-like field nearby, the metronome ratio at Sequencer+0x270, is never read
by the step time or candidate code: four different values gave identical dispatches (S-F012). The
absence of per-track length, scale or polymeter on the whole timing path is shown on
[nudge.md](nudge.md) (S-F024).

## The swing offset law (S-F013)

`Swing` slot 4 (`0x1a8968`, the RTTI name is `Swing::getSwingPpq`) takes the already-nudged time t:

```math
f = t - \operatorname{trunc}(t)
```

```math
w(f) = \begin{cases}
f/3 & 0 \le f \le 0.25\\
1/12 - (f-0.25)/3 & 0.25 < f \le 0.5\\
(f-0.5)/3 & 0.5 < f \le 0.75\\
1/12 - (f-0.75)/3 & 0.75 < f \le 1
\end{cases}
\qquad \mathrm{swing}(t) = \frac{amount}{100}\cdot w(f)
```

`amount` is the int at `**(Swing+4)` (S-F017). w is a triangle with a period of 0.5 QN: zero at
f = 0 and 0.5 (the 8th positions), peak 1/12 QN at f = 0.25 and 0.75 (the odd 16ths).

Because un-nudged steps sit at t = k/4, only odd steps ever move, by exactly (a/100)/12 QN; even
steps never move, whatever the pattern length (13, 16 and 64 steps tested) (S-F018). A nudged step sits
between grid points and is moved by the triangle at its own position (in one test with random
nudges at swing 100, 385 of 518 events moved, all matching).

| Amount a | Delay of an odd 16th | At 120 BPM | Long : short 16th pair |
|---|---|---|---|
| 0 (default) | 0 | 0 | 1 : 1 |
| 50 | 1/24 QN = 1/6 of a 16th | 20.833 ms | 7 : 5 |
| 100 (maximum) | 1/12 QN = 1/3 of a 16th | 41.667 ms = 1,837.5 samples | 2 : 1 (triplet shuffle) |

The 50 row follows from the formula; the 0 and 100 rows were checked on the real routine (E1:
33,626 real calls, 0 mismatches) (S-F018).

## The swing amount (S-F017, S-F018)

### Source: one per-project value

The chain from the `Swing` object to its amount (S-F017):

- The `Swing` constructor `0x1a8d70` builds a 0xc-byte object: +0 vptr, +4 a pointer to a cell
  (int\*\*), +8 a magic word. Its only caller is in sys slot 55 (`0x1bd0ac`). The object is stored at
  sys+0x5c8 and handed to the Sequencer constructor (Sequencer+0x1c8).
- The cell is **`ProjectManager`+0x3d8**. The project manager (sys+0x58c, ctor `0x342734`) embeds
  a `prj::ProjectData` at +0x198 and sets +0x3d8 to point at that `ProjectData`'s +0x48 (accessor
  `0x359d10`). Its neighbours set +0x3d0 → the project tempo (+0x50, see [tempo.md](tempo.md)) and
  +0x3d4 → +0x45.
- **Amount = int `prj::ProjectData`+0x48, project property `swingRate`.** The property descriptor
  (vtable `0x8a38d0`) has load `0x338e8c`, save `0x33874c`, reset `0x336868`, copy `0x335920` and
  debug text `0x336128`.

The swing is **per project**: not per pattern, track or scene, and no track can opt out. No other
store re-points `ProjectManager`+0x3d8; the file contains no string for a per-pattern, per-track or
per-scene swing or for a swing resolution; and in emulation every dispatched step index had the
same offset on all tracks. A write through a computed address is not excluded. The project manager
also holds a second `ProjectData` at +0x270 that `Swing` does not read (role unknown, S-H025).

### Range, default, setter and UI (S-F018)

- **`Swing::setSwing`** (slot 3, `0x1a8a50`) clamps its int argument to **0…100**, logs
  "setSwing : lowerLimit=0 / upperLimit=100, value=…", and stores directly into
  `ProjectData`+0x48 (no lock, no task). `getSwing` is slot 2 (`0x1a8958`). The audio system hands
  out the `Swing` object through `IAudioSystem` slot 7 (thunk `0x1b9134` → `0x1b913c`).
- **Default 0** (`0x34ee20`, stored by the `ProjectData` constructor; the real reset slot gives 0).
- **Project load** (`0x338e8c`) stores int(value) **without a clamp**. Whether an out-of-range file
  value reaches playback is a *guess* (S-H026).
- **UI**: the BPM/QUANTIZE popup controller (vtable `0x86a124`, slot 18 `0x1eb998`) does
  setSwing(clamp(getSwing() + delta, 0, 100)) and redraws. That delta is 1 per encoder detent and
  that the screen shows "SWING n %" (UI images `f_1_p0369_swingpercent`, `f_1_p0189_swing`) are
  *likely*.

## Pattern length

One field sets the step count for all tracks: **PatternData+0x28** (u8), the length byte of the
step-matrix object at PatternData+0x24, built by `0x353bc4` inside the `PatternData` constructor
(`0x35de70`). Its lower limit is 4, its upper limit is `prj::Config`+0x14 (64), and its initial value
is 16. The setter `0x35428c` clamps to 4…64 and logs. Range **4…64 steps, default 16**. That the
config value stays 64 is *likely*: only its constructor writes it (S-F016).

Run-time copies (S-F016):

- **`PlayHeadManager` head 0 length** = PatternData+0x28 × 0.25, set every block at `0x191314` (the
  loop wrap, [clock-and-transport.md](clock-and-transport.md#playheadmanager-heads-and-the-loop-wrap-s-f009)).
- **Sequencer +0x22c** (int N) and **+0x230** (N × 0.25 QN), used by the candidate window and the
  in-block test. Written by `prepareToPlay`, by the Sequencer's own setter (slot 143) and by the
  `processBlock` tail. The tail copies the length when the block is the loop-end block (16th index
  of end = 0 and start index ≠ 0), or when +0x22c differs from PatternData+0x28 read at block start.
  The same branch sets a per-track byte at +0xe2c + 0xa0·t for all tracks (role unknown, S-H023).

**Slot 143** (`0x1925ac`, the Sequencer's own length setter). Off the audio thread it posts a task
that runs in the task drain after the tail; there it calls `0x35428c` and writes +0x22c / +0x230 in
the same call. So through slot 143 there is **no lag block**. It stores its *unclamped* argument
into +0x22c, so if any caller passed N outside 4…64, that N would reach the candidate window for at
least one block (callers not bounded, S-H024). Growing the length copies the existing steps into the
new range.

If PatternData+0x28 changes **without** slot 143, the `PlayHeadManager` wraps at the new length in
that block while the window and the in-block test still use the old one until the tail copies it
(`confirmed` code and emulation). Whether the device ever does this is a *guess* (S-H010; see
[patterns-scenes-arrangement.md](patterns-scenes-arrangement.md)). Length changes of 16 → 13 → 64
→ 5 and 13 → 4 → 37 during play were emulated with 0 mismatches.

## The bit-exact dispatch model (S-F014)

[seq_steps.py](../../tools/seq/seq_steps.py) imports only `math` and `seq_clock` and reads no
emulator state. Per block, while playing:

1. Take pos, end, L and the 16th index i of head 0 from the clock model (S-F008, S-F009).
2. If len < pos, pos := fmod(pos, len) once (the in-block test's re-wrap, done by the loop-start
   test).
3. Collect the candidates (window rule, S-F010). With N = 1, 2 or 3 the code uses the fixed sets
   {0}, {0, 1}, {0, 1, 2}; the window rule applies from N = 4.
4. For each candidate: t = stepTime(nudge on, swing on) → in-block test → Δ → offset → dispatch.
5. Tail: copy the length if the tail condition holds.

**Order within a block.** The collect routine walks the tracks in ascending order, skips a track
whose byte +0x21b + t is set, and for each track pushes its third, second and first candidate if
the step is programmed (`StepData_isProgrammed` `0x351128`: track ≠ −127 and step ≠ −126). The
pattern loop then walks this list **from last to first**. So dispatch order is **track 15 down to
track 0**, and within a track in window order (ascending, except at the loop wrap, where step N−1
comes before step 0).

**Validity domain:** internal sync, n = 64, fs = 44,100, retrigger locks 11 and 12 empty, no pending
realtime items, the pattern-switch byte +0x238 = 0, no mute. The receiver branch for track type 2
was not exercised in this test.

**Nudge and the window.** On the real code (120 BPM, 16 steps, step 8, lock 10 = v in 1/192 QN,
tested in steps of 6): the step fires for v in −72…−54, −42…66 and 96, and never for −96…−78, −48
and 72…90. So a nudged step can be lost at specific values, not only beyond a threshold. The full
law, and why the UI range ±47 is almost always safe, is on [nudge.md](nudge.md) (S-F023).

## Offset law at the edges (S-F015)

The offset is clamp(trunc(n·Δ/L), 0, n−1) (E-F195, S-F010). In the S-F014 runs: 346 events at offset 0
(225 of them with Δ = 0, in the transport-start block), 271 at offset 63 with an unclamped value of
63, and 25 loop-wrap blocks with 375 events. No raw value was ≥ 64 or < 0.

- **The lower clamp is unreachable** from the pattern loop and the pending merge. The in-block test
  rejects t < 0 and returns early if len < pos, so every hit has Δ ≥ 0.
- **The upper clamp** needs Δ to round up to ≥ L. With nudge = swing = 0 (t = k/4 and
  0 ≤ pos < len), every Δ is exact and the clamp cannot act. With non-zero nudge or swing it is not
  excluded; that it never acts is *likely*. The clamp instruction is live: under an artificial
  negative head position that no known caller produces, the real `processBlock` turned a raw 64
  into offset 63.

## Swing in processBlock (S-F019)

With the amount set **only** through the real setter (the same `IAudioSystem` slot 7 → `setSwing`
sequence the popup uses), the real chain (`ClockManager` → `PlayHeadManager` → `Sequencer`) and the
model agree on every dispatch: 14 cases, 57,558 blocks, 9,501 dispatch events, amounts 0 / 23 / 37 /
50 / 64 / 77 / 100, requests of 150 (stored as 100) and −20 (stored as 0), 60.5 / 93.7 / 120 /
133.33 / 174 BPM, 13 / 16 / 64 steps, and one case with random nudges of up to ±96. Every candidate
step time, block range and raw offset matched too.

**Mid-play changes.** The new amount is read by the next `processBlock`: `setSwing` stores directly,
so there is no lag block. (On the device the UI thread writes the int without a lock, so the change
lands in the next audio block that reads it: *likely*.) Because swing moves an odd step's time, a
change can:

- **double-fire** an odd step: raise 0 → 100 while the play head is between the step's unswung and
  swung time. In one review case, step 1 fired at block 94 and again at block 122.
- **drop** an odd step for that pass: lower 100 → 0 after its unswung time has passed.

The real code and the model agree on both. "The first changed dispatch is the next odd step
reached" is **not** a general rule.

## Swing on retrigger repeats (S-F020)

The retrigger record time is computed **without** swing (`processStep` calls stepTime with swing
off, S-F012). But the `processBlock` retrigger loop then loads Sequencer+0x1c8 **without a null
check**, calls `Swing` slot 4 on the record time (+0x298 + 0x18·t) at `0x191468`, and adds the result
before the in-block test. The record then advances by fmod(t + interval, len), unswung. So each
repeat is swung **individually**, on an unswung grid anchored at the step's unswung time.

Example (120 BPM, swing 100, interval 1/8 QN, odd step 5 at 1.25 QN): the hit lands at 1.3333 QN
and the repeats at 1.4167, 1.5 and 1.6667 QN. At interval 1/6 QN the grid points 0.1667 and 0.5 move
to 0.2222 and stay at 0.5.

Swing is used on the pattern and pending-realtime paths (the pending path from the code only) and in
this loop. No LFO, FX, MIDI or CC user of `Swing` or `swingRate` was found. That there is none is
*likely*: a cached `ISwing` pointer would escape the scans. How the retrigger count and rate are
set is open (S-H013).

## 1.60 code map

| Address | What it is |
|---|---|
| `0x19401c` | `Sequencer_stepTime` (sd, nudgeFlag, swingFlag) |
| `0x191e04` / `0x1919cc` / `0x191cf8` / `0x194678` | its four call sites (pattern / pending / pending merge / retrigger record) |
| `0x19386c` | candidate window ("collect") |
| `0x351128` | `StepData_isProgrammed` |
| `0x3533bc` | `StepData` raw lock reader (lock 10 = nudge, [stepdata-and-locks.md](stepdata-and-locks.md)) |
| `0x191e4c`–`0x191e88` | offset clamp |
| `0x191448`–`0x191498` | retrigger loop: swing on each repeat |
| `0x1a8d70` | `Swing` ctor (sole caller `0x1bd0ac`) |
| `0x1a8958` / `0x1a8a50` / `0x1a8968` | `Swing` slot 2 getSwing / slot 3 setSwing (clamp 0…100) / slot 4 swing offset |
| `0x1b913c` (thunk `0x1b9134`) | `IAudioSystem` slot 7: returns the `Swing` object |
| `0x342734` | `ProjectManager` ctor (`ProjectData` at +0x198; +0x3d8 → `swingRate`) |
| `0x339448` | `prj::ProjectData` ctor |
| `0x359d10` | accessor init: cell → `ProjectData`+0x48 |
| `0x34ee20` | `swingRate` default (0) |
| `0x338e8c` / `0x33874c` / `0x336868` / `0x335920` / `0x336128` | `swingRate` load (no clamp) / save / reset / copy / debug text |
| `0x1eb998` | BPM/QUANTIZE popup slot 18: swing encoder |
| `0x1ec4a0` / `0x1ec474` | UI clamped set / get of the swing |
| `0x35de70` | `PatternData` ctor |
| `0x353bc4` | step-matrix object ctor (length byte at PatternData+0x28) |
| `0x35428c` | length setter, clamp 4…64 |
| `0x359284` | `prj::Config` ctor (+0x14 = 64) |
| `0x1925ac` / `0x1923b8` | Sequencer slot 143 set pattern length / its task body |
| `0x196628` | Sequencer slot 144: step count N (+0x22c) |
| `0x1916bc` / `0x1916c4` | `processBlock` tail: length copy |

## Known quirks

- **Step 0 is special.** Only step 0 wraps a negative time to the end of the pattern. With an odd
  step count and swing, the wrapped step 0 can be pushed past the loop end and never fire (exact rule
  on [nudge.md](nudge.md), S-F023).
- **Swing has no resolution setting.** It always acts on odd 16ths (f = 0.25, 0.75) (S-F018).
- **Swing is per project**, so changing it changes every pattern and track at once (S-F017).
- **Mid-play swing changes** can double-fire or drop an odd step once (S-F019).
- **Retrigger repeats are swung one by one** on an unswung grid, so a swung step's repeats are not
  evenly spaced (S-F020).
- **Slot 143 stores its argument unclamped** into the Sequencer's step count (S-F016).
- The step time comes from the header step field, not from the slot the record sits in (S-F012). That
  the UI always writes them equal is *likely* (S-H031).

## Validation evidence

- **Step time** (S-F012): 137 instruction assertions, and 24,576 direct calls of the real
  `0x19401c` (steps 0…63 × lock-10 values × track defaults × swing amounts × flag pairs), 0
  mismatches against `seq_steps.step_time`. Report hash `5ecacbba…fb95`, identical in the review
  re-run; the review also read the routine instruction by instruction.
- **Swing law** (S-F013, S-F018): amounts 0 / 37 / 100 on the real routine, 33,626 calls; the review
  added swing 50 and 23 through the real `processBlock`.
- **Dispatch model** (S-F014): real chain at 120 / 93.7 / 174 / 60.5 / 133.33 BPM × 13 / 16 / 64
  steps, 78,919 blocks, **11,845 dispatch events** identical in order, plus every block range,
  candidate list and 3,544,771 step-time values. The review wrote an **independent predictor** and
  ran it and `seq_steps.py` on 8 further cases (24,500 blocks, 3,233 events: 61.3–219.9 BPM, 4 / 7 /
  32 / 48 / 63 steps, random holes, ignored tracks, all 7 trigger types, nudges ±96, track defaults
  ±20, swing 23 / 50, mid-play length changes): both matched.
- **Swing in processBlock** (S-F017–S-F019): 85 instruction assertions; report hash `9ca8df84…b508`,
  identical in the review re-run. 14 cases, 9,501 events, plus 4 review cases with 2,892 events and a
  closed-form predictor; 0 mismatches.
- **Retrigger swing** (S-F020): every retrigger-loop evaluation at intervals 1/8 and 1/6 QN and
  amounts 0 / 50 / 100 equals record + swing(record) bit for bit; the review added an odd-step case.
  The interval was chosen by the test, not taken from a real rate lock.
- **Refuted first guesses**: "step time = index × a pattern or track step length" (it is a constant
  0.25 QN); "swing is per pattern or per track" (per project); "swing never touches retrigger" (it
  swings every repeat).

## Unknowns

- How retrigger count and rate are set, and realtime recording (S-H013).
- What an out-of-range `swingRate` from a project file does (S-H026).
- The callers of slot 143 and the range they pass (S-H024); whether a pattern switch or project load
  changes the length without slot 143 (S-H010; pattern switching is on
  [patterns-scenes-arrangement.md](patterns-scenes-arrangement.md)).
- The role of the second `ProjectData` in the project manager (S-H025) and of the per-track byte
  +0xe2c (S-H023).
- The pending-realtime swing path was read in the code but not emulated.
- n ≠ 64 and external sync were not run.

## Model

[tools/seq/seq_steps.py](../../tools/seq/seq_steps.py): own code, no firmware bytes, standard
library only (plus [seq_clock.py](../../tools/seq/seq_clock.py)). Functions:

- `step_time(step, lock10, track_nudge, seq_len, swing_amount, nudge_flag, swing_flag)`: S-F012.
- `swing_offset(t, amount)` and `clamp_swing(v)`: S-F013 and the `setSwing` clamp (S-F018).
- `candidate_indices`, `collect` and `window_fires`: the candidate window (S-F010, S-F014; closed form
  for N ≥ 4).
- `SeqStepsModel(tempo, steps, pattern, track_nudge, swing_amount, n, ntracks, ignore)`: the full
  per-block path. `start()` starts the transport, `block(tempo)` runs one block and returns the head
  range, the candidates with their times, and the dispatch events (track, step, type, offset, Δ, raw
  offset). `steps`, `track_nudge` and `swing_amount` can be constants or functions of the block
  number, for mid-play changes.

The model does **not** schedule retrigger repeats, pending realtime items or pattern switches; keep
to the validity domain under [S-F014](#the-bit-exact-dispatch-model-s-f014).
