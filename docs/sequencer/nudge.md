# Nudge: per-step and per-track micro-timing

Part of [The sequencer in firmware 1.60](README.md). Findings S-F021–S-F025, with S-F012–S-F016
(step time, window, offsets, pattern length) and S-F019 (mid-play swing changes) for the
surroundings, in the [findings ledger](../../research-notes/S-sequencer/findings-ledger.md).
Model: [tools/seq/seq_steps.py](../../tools/seq/seq_steps.py) (uses
[tools/seq/seq_clock.py](../../tools/seq/seq_clock.py)).

## Summary

Nudge is **fully reconstructed** on the 1.60 timing path. A step can be moved earlier or
later in units of **1/192 quarter note** (1/48 of a 16th). The amount comes from one of two
places:

- the step's own **lock 10** (a per-step parameter lock), or
- the track's **default nudge**, the project property `offset` in `prj::SequencerData`
  (offset `+0x2c`).

**Any non-empty lock 10, including 0, replaces the track default.** The two are never added
(S-F021). The track default has a code-declared range of **−47…+47** (±0.2448 QN) and a
default of 0; its setter stores the value directly, without a clamp (S-F022).

Whether a nudged step fires is decided by the Sequencer's three-step candidate window, not
by the nudge value alone. The exact rule is known and was checked against the real
`processBlock` on 9,059 + 9,370 dispatch events with 0 disagreements (S-F023). Within the UI
range a nudged step always fires, with three exceptions: −47 can be lost above
**215.33 BPM**, step 0 with a small negative nudge can be lost on odd-length patterns with
swing, and a negative nudge on step 0 makes it fire at the **end** of each pass, not at
transport start (S-F023).

There is **no per-track step length, step count, scale or independent loop** on the 1.60
timing path: nudge, the retrigger fields and the "ignore track" byte are the only per-track
timing inputs (S-F024). Nudge changes made while playing are used in the very next audio
block and, like swing changes, can make a step fire twice or not at all in that pass
(S-F025).

None of this has been compared with an SP-16. All results are static reads of the 1.60
code plus emulation of the real code (internal sync, 64-sample blocks, 44,100 Hz).

## Where it sits

Nudge is one term of the step time law (S-F012). Per audio block the Sequencer collects up to
three candidate steps per track, computes each candidate's time in quarter notes (QN), and
fires the ones whose time falls inside the current block. The step time and the window are
described in [step-timing-and-swing.md](step-timing-and-swing.md); the block clock in
[clock-and-transport.md](clock-and-transport.md); the lock words in
[stepdata-and-locks.md](stepdata-and-locks.md).

| Source | Where it lives | Scope | Range in code | Default | Setter |
|---|---|---|---|---|---|
| Per-step nudge | lock 10 = StepData `+0x34` (signed 22-bit field) | one step | −2,097,152…2,097,151 stored, no clamp; step editor −47…+47 is *likely* | empty (−32768) | `setAsIndex` `0x351814` |
| Per-track default | `prj::SequencerData` `offset` `+0x2c` (int) | one track (one per scene *likely*) | `juce::Range(−47, 48)` → −47…+47 | 0 | `ISequenceParameter` slot 2, parameter 10 |

```mermaid
flowchart TD
  L10["lock 10 of the step<br/>(StepData +0x34)"] --> Q{"empty<br/>(−32768)?"}
  Q -- "no (any value, even 0)" --> V["v = lock 10"]
  Q -- yes --> D["v = SequencerData +0x2c<br/>(track default)"]
  D --> V
  V --> T["t = step · 0.25 + v · (1/192) QN"]
  T --> W{"step 0 and t < 0?"}
  W -- yes --> WR["t += pattern length (QN)"]
  W -- no --> SW
  WR --> SW["+ swing offset of t (if swing on)"]
  SW --> WIN["3-index window + in-block test<br/>→ fire, sample offset"]
```

## The law

The step time computed by `Sequencer_stepTime` `0x19401c` for a pattern step, in the order
the code evaluates it (S-F012, S-F021):

```math
v = \begin{cases} \text{lock}_{10} & \text{if lock}_{10} \ne -32768 \\ \text{SequencerData}[\text{track}].\text{offset} & \text{otherwise} \end{cases}
```

```math
t = s \cdot 0.25 + v \cdot \tfrac{1}{192} \quad\text{(QN, double; multiply and add not fused)}
```

If s = 0 and t < 0, the pattern length in QN is added (so step 0 wraps to the end of the
pattern). Then, if swing is on, the swing offset of the already-nudged t is added (S-F013; see
[step-timing-and-swing.md](step-timing-and-swing.md)).

- s is the step field of the StepData header, not the array slot (S-F012).
- The empty test is a single compare against −32768 (`cmn r0, #0x8000` / `beq` at
  `0x1940a8`). Any other value of lock 10, including 0, is used as is. Example from the real
  code: lock 0 with a track default of 13 gives t = 0.75 for step 3; with lock 10 empty the
  same step gives 0.8177 (S-F021).
- The UI readers `0x2fb874` and `0x2fc740` use the same priority (S-F021).
- Only step 0 wraps. A positive nudge that pushes the last step past the pattern end does
  not wrap (see the edge cases below).

## Per-step nudge: lock 10

Lock 10 is the lock word at StepData `+0xc + 4·10` = **`+0x34`** (S-F021). Its value is the
signed 22-bit field of the lock word; `getAsIndex` `0x3533bc` extracts it with a signed
bit-field extract at `0x3533e4`. The full lock-word packing is in
[stepdata-and-locks.md](stepdata-and-locks.md) (S-F033).

- **No clamp in storage.** `setAsIndex` `0x351814` takes the generic path (value & 0x3fffff),
  so every value from −2,097,152 to 2,097,151 round-trips, and larger values wrap (S-F021).
- **Empty** is the sentinel −32768. Writing −32768 reads back as empty, so a nudge of exactly
  −32768 cannot be stored (S-F021).
- **UI range.** That the step editor limits lock 10 to −47…+47 is *likely*: the range is
  data-driven and the same as the track default (S-F022), but the widget was not emulated
  (S-F021, S-H027).
- **Realtime recording.** That recording pads in realtime (`setRealTimeSequenceData`
  `0x1901b8`, writes at `0x190614` / `0x190cfc` / `0x190d70`) stores the quantise residual in
  lock 10 is a *guess* (S-H013).

## Per-track default nudge: `prj::SequencerData.offset`

`prj::SequencerData` (typeinfo `0x8ac924`, vtable `0x8ab830`) has exactly **five project
properties** (S-F022):

| Offset | Property | Type | Role |
|---|---|---|---|
| `+0x24` | `retriggerCount` | int | retrigger count, range (1, 65) |
| `+0x28` / `+0x2a` | `retriggerSpeed` | u16 fraction | retrigger speed, range (0, 9) |
| **`+0x2c`** | **`offset`** | int | **default nudge of the track** |
| `+0x30` | `stepShiftArea` | — | not on the timing path (S-F024) |
| `+0x34` | `transpose` | — | not on the timing path (S-F024) |

The `offset` descriptor (vtable `0x8ab8b0`) (S-F022):

- **load** `0x36379c`: identifier "offset", read as an int, **unclamped**;
- **save** `0x369e00`; **copy** `0x361ccc`; **debug** `0x36bca8`;
- **reset** `0x366800` → `0x34ff68` = **0** (the same static is used on the constructor
  side, caller `0x3745ec`).

**Setter.** The Sequencer's `ISequenceParameter` interface (sub-object `+0x80`, vtable
`0x85e72c`) slot 2 (thunk `0x19dd7c` → `0x19dd84`, arguments track, parameter, value):

- parameter 10 → a **direct store** into `+0x2c` (at `0x19de40`): **no clamp, no task
  post**, so the value is visible to the next audio block;
- parameter 11 → `+0x24` (retrigger count); parameter 12 → `+0x28`/`+0x2a` through
  `0x34fcc0` (retrigger speed).

Slot 3 `0x19dea4` is the getter, slot 4 `0x19dfc0` the text formatter, slot 5 `0x19e1c8`
the range (S-F022).

**Range.** The code declares `juce::Range(−47, 48)` (constant at `0x34ff60`, returned by
`0x34ff50`). Its only callers are `ISequenceParameter` slot 5 (`0x19e240`) and the UI
dispatcher `0x304554` case 6, which uses end − 1. So the inclusive range is **−47…+47** =
±0.2448 QN, just under a 16th (S-F022). Values outside it can still reach `+0x2c` through the
setter or a project load; they behave as the window law below predicts.

**Owner.** Each track's default lives in a `SwitchableObject<SequencerData, 17>` (vtable
`0x859d98`): 17 object pointers at `+0xc`, an identity map at `+0x50` and, at `+8`, a pointer
to a shared index cell (ScenePatternDataSet `+8`). The current object is
object[map[*cell]]; if *cell > 16, an assertion is logged and object 0 is used (structure
*confirmed*, emulated on stand-ins). `HexaTrackAudioSystem` slot 55 stores the per-track
pointers at Sequencer `+0x178 + 4·track`, from
`ScenePatternDataSet::getTrackDataSet<SequencerData>(t)` `0x18329c`; the same loop fills the
PlaybackData, AmpEnvelopeData and MidiData tables (S-F022). That the cell is the **current
scene index**, so that each track has one default nudge per scene, is *likely* (class names;
the cell's writer was not traced; S-H027).

## Nudge × window law

The Sequencer does not test every step every block. It builds a window of three candidate
step indices per track from the block's position, then fires a candidate only if its time
falls in the block (S-F010, S-F014; see [step-timing-and-swing.md](step-timing-and-swing.md)).
A nudge moves the time but not the window, so a step nudged far enough leaves the window
and is lost. The exact rule (S-F023):

1. Take the step's time τ from the law above.
2. Find the block [P, P+L) that contains τ (wrap-aware in-block test; no block contains τ if
   τ < 0 or τ ≥ the pattern length).
3. Let i be the 16th index of P and f = fmod(4·E, 1), where E is that block's end.
4. The step fires in that block **iff (s − i) mod N ∈ {N−1, 0, 1} when f < ½, or ∈ {0, 1, 2}
   when f ≥ ½**, where N is the pattern's step count (4…64).

The blocks partition each pass exactly, so with settings that do not change, a step fires
**at most once per pass** (S-F023).

**Continuum form.** Let d = 4τ − s be the step's displacement in 16ths, reduced into
[−N/2, N/2) because the window wraps:

```math
\text{fires on every pass} \iff -1.5 \le d < 1.5
```

and never otherwise, except within one block length (4L, in 16ths) of d = −1 and d = ±1.5
(±2 for N = 4), where the block boundaries decide (S-F023). Without swing d = v/48, so the
whole UI range |v| ≤ 47 gives |d| ≤ 0.979, inside the window.

### Edge cases (all shown on the real code)

| Case | What happens | Condition |
|---|---|---|
| (a) **−47 at high tempo** | lost on some passes, depending on the block phase | block length L > 1/192 QN ⇔ tempo > 44100·60/(64·192) = **215.33 BPM** at swing 0 (swing raises the threshold slightly). −46 is never lost. |
| (b) **Step 0, v < 0** | wraps to len + v/192 and fires at the **end** of each pass, in or just before the loop-wrap block; never at transport start | any negative v on step 0 |
| (c) **Step 0, odd N, swing a** | swing is added after the wrap and pushes t ≥ len; the step **never fires** | odd N and \|v\| ≤ 48a/(300+a), v < 0 (v −12…−1 at a = 100; −5…−1 at a = 37; −8…−1 for N 7 at a 64). Never for even N. |
| (d) **Last step N−1, v > 0** | v ≤ 47 fires every pass; v ≥ 48 puts t ≥ len and the step **never fires** (only step 0 wraps) | v ≥ 48 (outside the UI range) |

The tempo threshold in (a): the high-tempo critic runs saw 0 losses at 215.3 and 215.4 BPM
and losses at 217.5 and 219.99 BPM (S-F023). The clock clamps the tempo to 60…220
([tempo.md](tempo.md), S-F027), so 215.33…220 BPM is reachable.

**Values outside the UI range** follow the same rule. For example, at 120 BPM with 16 steps
and step 8, lock 10 values −72…−54, −42…66 and 96 fire, while −96…−78, −48 and 72…90 do not
(steps of 6). So a far-nudged step can be lost at specific values, not only beyond a single
threshold (S-F014, S-F023).

## No per-track length, count, scale or loop (S-F024)

The 1.60 timing path has **one step length for the whole pattern** (the constant 0.25 QN)
and **one step count for all tracks** (`PatternData +0x28`, 4…64, default 16; S-F016). There is
no per-track step length, step count, time scale (1/32, triplets) or independent track loop
(polymeter) (S-F024, *confirmed* for direct code):

- **Project properties.** No `prj::` property is a per-track length, count, scale or loop
  length. The timing-like names belong elsewhere: ArrangementData `length` (section length),
  MidiNoteData `length`, LfoData, ScaleData (pitch scale), ProjectData (`swingRate`,
  `projectBpm`, pattern/pad quantize units) and SceneData `bpm`. `prj::TrackData` has nine
  properties: trackMode, triggerMode, instrument, chokeGroup, volume, pan, soloSetting,
  muteSetting, colourIndex.
- **One length object per pattern.** The length-object constructor `0x353bc4` has a single
  caller, the PatternData constructor (`0x35e068`).
- **What the timing code reads per track.** stepTime reads only SequencerData `+0x2c`;
  processStep reads only `+0x24`/`+0x28` (retrigger, S-F020). `stepShiftArea` and `transpose`
  are read elsewhere: 16 different values of each, set through the real copy slots, left
  the dispatch unchanged.
- **No strings.** No polymeter, triplet, micro-timing, step-length or track-length string
  exists. `SimpleClockGenerator::setTimeSigniture` `0x1a5a04` has no direct caller and no
  stored pointer (never reached: *likely*). The UI names `ParameterLengthWidget` and
  `f_1_p1148_barstep` are unidentified; nothing links them to timing (S-H027).

Limits: a reader through a computed address is not excluded, and the PlayHeadManager heads
1–17 (S-H022, deferred) were not investigated.

## Mid-play changes (S-F025)

A change of a track default (slot 2) or of a lock 10 (`setAsIndex` on the live StepData,
including back to empty) made between blocks k−1 and k is **used in block k**. There is no
lag block. As with swing (S-F019), a change can:

- **double-fire** a step: track default −47 → +47 at 1.0 QN made step 4 fire twice in that
  pass;
- **drop** a step: +47 → −47 at 2.0 QN dropped step 8.

This happens because the step's time jumps across the current position. With static
settings a step fires at most once per pass (S-F023).

## Data layout

| Object | Offset | Contents |
|---|---|---|
| StepData | header `+4` | step field s (used for the time, S-F012) |
| StepData | `+0x34` | lock 10 (per-step nudge), signed 22-bit value field; empty −32768 |
| `prj::SequencerData` | `+0x2c` | `offset` (default nudge), int, default 0 |
| `SwitchableObject<SequencerData, 17>` | `+8` / `+0xc` / `+0x50` | → shared index cell / 17 object pointers / identity map |
| Sequencer | `+0x178 + 4·t` | → SwitchableObject of track t |
| Sequencer | `+0x80` | `ISequenceParameter` sub-object |
| Sequencer | `+0x21b + t` | "ignore track" byte (a non-zero track is skipped by collect, S-F014) |
| Sequencer | `+0x22c` / `+0x230` | step count N / pattern length in QN (N·0.25) |

## 1.60 code map

| Address | What it is |
|---|---|
| `0x19401c` | `Sequencer_stepTime(this, sd, nudgeFlag, swingFlag)` |
| `0x1940a8` | empty test of lock 10 (−32768 → track default) |
| `0x3533bc` | `StepData_getAsIndex` (signed 22-bit field) |
| `0x351814` | `StepData_setAsIndex` (generic path, no clamp) |
| `0x19dd7c` → `0x19dd84` | `ISequenceParameter` slot 2 setter (10 = offset, 11 = retrigger count, 12 = retrigger speed) |
| `0x19de40` | the direct store into SequencerData `+0x2c` |
| `0x19dea4` / `0x19dfc0` / `0x19e1c8` | `ISequenceParameter` slots 3 / 4 / 5: getter / text / range |
| `0x34ff50` / `0x34ff60` | range getter / constant `Range(−47, 48)` |
| `0x34ff68` | default 0 (reset and constructor side) |
| `0x36379c` / `0x369e00` / `0x366800` / `0x361ccc` / `0x36bca8` | `offset` load / save / reset / copy / debug |
| `0x8ab830` / `0x8ab8b0` | SequencerData vtable / `offset` descriptor vtable |
| `0x8ac924` | SequencerData typeinfo |
| `0x18329c` | `ScenePatternDataSet::getTrackDataSet<SequencerData>` |
| `0x859d98` | `SwitchableObject<SequencerData, 17>` vtable |
| `0x2fb874` / `0x2fc740` | UI readers (same lock-first priority) |
| `0x304554` | UI dispatcher (case 6 uses the range, end − 1) |
| `0x19386c` | collect (3-index window, S-F010) |
| `0x353bc4` | the length-object constructor (single caller `0x35e068`) |
| `0x1a5a04` | `SimpleClockGenerator::setTimeSigniture` (no caller found) |

## Known quirks

- **Lock 10 = 0 is not "no nudge".** It overrides a non-zero track default and plays the step
  exactly on the grid. Only an empty lock falls back to the default (S-F021).
- **The track default setter does not clamp.** The −47…+47 limit is a UI range only (S-F022).
- **Negative nudge on step 0** moves it to the end of the pattern: it plays just before the
  loop point on every pass, and nothing plays on the downbeat when the transport starts
  (S-F023).
- **Small negative nudge on step 0 + swing + odd step count** silences step 0 completely
  (S-F023, edge c).
- **−47 above 215.33 BPM** is occasionally lost, depending on where the block boundaries fall
  (S-F023, edge a).
- **Changing a nudge while playing** can double-fire or drop the step in that pass (S-F025).

## Validation evidence

- **Lock 10 and priority** (S-F021): 98 instruction assertions plus 84 real stepTime cases;
  report `48265bcb…4ef1`, re-run identically by the review, which also read `0x3533e4` and
  `0x1940a8` itself.
- **Track default** (S-F022): −47…47 and 22 storage-only values through the real slot 2 into the
  real stepTime: 6,318 calls, 0 mismatches against the model. Descriptor census by typeinfo
  names (five names, each debug string once).
- **Window law** (S-F023): 16 cases, 53,490 blocks, 9,059 dispatch events through the real
  clock → play head → Sequencer chain; tempos 93.7 / 120 / 215 / 219.9 BPM; N 4 / 13 / 16 / 64;
  swing 0 / 37 / 100; every lock 10 value −47…47 plus −2,097,152, −1,000, ±48…±96 in steps of
  6, 1,000 and 2,097,151; every default −47…47 plus ±48 / ±72 / ±96. 0 disagreements between
  the real code, `seq_steps.py` and the rule. The review's own predictor (not using
  `seq_steps.py`): 12 cases, 9,370 events, 0 mismatches.
- **Step 0 + odd N + swing** (S-F023): the closed form |v| ≤ 48a/(300+a) checked on the real
  stepTime for N 13 / 15 / 16 / 4, swing 0 / 1 / 37 / 50 / 100, v −47…−1.
- **No per-track length** (S-F024): descriptor census, a single length-object caller, string
  scans, and 16 values each of `stepShiftArea` and `transpose` with unchanged dispatch.
- **Bit-exact with nudges, mid-play** (S-F025): 7 cases, 29,642 blocks, 4,505 events at
  93.7 / 120 / 133.33 / 174 BPM, N 4 / 13 / 16 / 64, swing 0 / 37 / 64 / 100, mixed lock-10 and
  track-default nudges set through the real `setAsIndex`, slot 2 and `setSwing`; 0 mismatches
  (13,564 events together with the window-law runs).
- **Validity domain** (S-F025): 64-sample blocks, 44,100 Hz, internal sync, retrigger locks 11/12
  empty, no pending realtime items.

## Unknowns

- What the SequencerData selector cell holds at run time (current scene *likely*), and the
  step editor's lock-10 limit (*likely* −47…+47) (S-H027).
- How realtime recording writes lock 10 (S-H013).
- What the UI names `ParameterLengthWidget` and `f_1_p1148_barstep` are (S-H027).
- Users of PlayHeadManager heads 1–17 (S-H022, deferred).
- Not emulated: the SequencerData and ScenePatternDataSet constructors (layout from static
  reads), the `offset` load path, and the UI widgets.

## Model

[tools/seq/seq_steps.py](../../tools/seq/seq_steps.py): own code, no firmware bytes. Imports
only `math` and [seq_clock.py](../../tools/seq/seq_clock.py).

- `step_time(step, lock10, track_nudge, seq_len, swing_amount, …)` is the step time law,
  including the lock-first priority, the step-0 wrap and swing.
- `window_fires(s, i, f, N)` is the closed form of the three-index window.
- `SeqStepsModel(tempo, steps, pattern, track_nudge, swing_amount, …)` runs the clock and the
  step path block by block and returns the dispatch events (track, step, type, sample offset).
  `pattern` maps (track, index) to (step field, type, lock 10); `track_nudge` is a
  {track: value} map or a function of the block number, so mid-play default changes can be
  modelled as the firmware sees them (used from the block after the call).

Validity: internal sync, 64-sample blocks, 44,100 Hz, retrigger locks empty, no pending
realtime items, no pattern switch, no mutes.
