# Clock and transport

Part of [Sequencer in firmware 1.60](README.md). Findings S-F001–S-F011 in the
[sequencer findings ledger](../../research-notes/S-sequencer/findings-ledger.md), with
effects findings E-F014, E-F193, E-F195, E-F196 and E-F200 for the surroundings
([effects ledger](../../research-notes/F-effects/findings-ledger.md)). Model:
[tools/seq/seq_clock.py](../../tools/seq/seq_clock.py).

Scope: `EP085_Main_R` 1.60, 12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`.
Every address below is for this file only. See [DISCLAIMER.md](../../DISCLAIMER.md).

## Summary

This page covers the musical clock and the transport of the 1.60 sequencer: the `Sequencer`
object itself, the play state, where the play position lives, how the position advances
once per audio block, and the order in which `Sequencer::processBlock` does its work.

The main results:

- The **`Sequencer`** is one 0x1890-byte object with nine interfaces, built once by the
  audio system (S-F001, S-F002). It owns the **play state** (S-F004) and the per-track step state.
- The **play position while playing is not in the Sequencer.** A separate
  `PlayHeadManager` advances it, and a `ClockManager` holds the tempo. Both run before the
  Sequencer in the same audio callback (S-F005, S-F007).
- The clock is an **accumulator** in quarter notes. Every block adds n · bps, with bps
  derived from the clamped tempo. The block length L that the Sequencer uses is the
  difference of two accumulated values, so it is **not** exactly n·BPM/(60·fs). A bit-exact
  model has to accumulate the same way (S-F008).
- The loop wrap is an `fmod` by the pattern length, done inside the `PlayHeadManager`
  (S-F009).
- Steps are selected in two stages: a **3-step candidate window** around the play head, then an
  exact **in-block test** per candidate. The sample offset of a hit is
  clamp(trunc(n·Δ/L), 0, n−1) (S-F010).
- Inside `processBlock`, the order is fixed: pending realtime hits → pattern steps →
  retrigger repeats → task drain (S-F011).

The clock model [seq_clock.py](../../tools/seq/seq_clock.py) is **bit-exact to the real
1.60 `ClockManager` and `PlayHeadManager` code run in a single-function emulator**, over
4,900 blocks at five tempos, a tempo change and the upper tempo clamp (S-F008). Nothing here was
measured on a physical SP-16.

Units: every position, length and time on this page is in **quarter notes (QN)**, the JUCE
"ppq" unit. One 16th step is 0.25 QN. fs = 44,100 Hz and n = 64 samples per block (E-F014).

## Where it sits

The audio system object (`HexaTrackAudioSystem`, written **sys** below) builds the clock objects
and the Sequencer in its graph-building slot 55 (`0x1bc8d4`) and keeps them at fixed offsets
(S-F002, S-F007):

| Object | Where | Role |
|---|---|---|
| `ClockManager` | sys+0x578 (vptr `0x860ebc`) | holds the tempo; sends the clamped tempo to the clock generator every block |
| `FlexibleClockGenerator` → `SimpleClockGenerator` | sys+0x584 | the quarter-note accumulator |
| `PlayHeadManager` | sys+0x588 (vptr `0x861314`) | 18 play heads; advances them every block; loop wrap |
| `Sequencer` | sys+0x598 | play state, step selection, dispatch to the tracks |
| `Swing` | sys+0x5c8 (vptr `0x861564`) | swing amount and law ([step-timing-and-swing.md](step-timing-and-swing.md)) |

All of them run in the **pre `ProcessorChain`** at sys+0x3ac. Its members are appended in this
order and run forward once per audio callback by `ProcessorChain::processBlock` `0x1b8aec`
(S-F007):

```mermaid
flowchart LR
  A["sys+0x5f8"] --> B["sys+0x5fc+0x18"] --> CM["ClockManager+8<br/>tempo → clamp → clock"] --> PHM["PlayHeadManager+0x10<br/>advance heads, wrap"]
  PHM --> D["sys+0x594"] --> E["sys+0x590"] --> F["sys+0x5a4+0x10"] --> SEQ["Sequencer<br/>select and dispatch steps"] --> G["sys+0x610"]
  SEQ -. "triggers (E-F193)" .-> INS["Insert FX processors, players<br/>(multiTrackUnit, after the pre chain, E-F200)"]
```

So in every callback the clock advances **before** the Sequencer reads it. The
`ClockManager` and `PlayHeadManager` block routines are reached only through their vtables;
there is no direct call (S-F007). That the six members not emulated here (sys+0x5f8 etc.) do not
touch the clock is *likely*. After the pre chain, the 32 Insert FX processors run, then the
post chain (E-F200, see [effects: ducker.md](../effects/ducker.md) for the trigger side).

## The Sequencer object

**RTTI and interfaces (S-F001).** Typeinfo `0x85e96c` is the multiple-inheritance class
`9Sequencer` with nine public, non-virtual bases:

| Sub-object | Interface | Vtable (address point) | Slots |
|---|---|---|---|
| +0x00 | `IAudioProcessor` (a `juce::AudioProcessor`) | `0x85e4dc` | 146 |
| +0x80 | `ISequenceParameter` | `0x85e72c` | 6 |
| +0x84 | `IStepSequenceEditor` | `0x85e74c` | 34 |
| +0x88 | `IRealTimeSequenceEditor` | `0x85e7dc` | 8 |
| +0x8c | `ISequencerTransport` | `0x85e804` | 39 |
| +0x9c | `IScenePatternSwitchListener` | `0x85e8ac` | 6 |
| +0xa0 | `ISceneEditListener` | `0x85e8d0` | 24 |
| +0xa4 | `ITrackListener` | `0x85e938` | 5 |
| +0xa8 | `ILfoProcessor::ListenerOnFullTrigger` | `0x85e954` | 3 |

Primary slot 3 is `prepareToPlay` (`0x191130`), slot 5 is `processBlock` (`0x191218`), slot 116
returns the play state. The transport's start/toggle and stop entries are `ISequencerTransport`
slots 3 and 5 (thunks `0x198184` → `0x19818c`, `0x198550` → `0x198558`).

**Size and construction (S-F002).** sizeof(Sequencer) = **0x1890** (6,288) bytes. There is
exactly one construction site, in sys slot 55: `operator new(0x1890)`, then the constructor
`0x19484c`, and the pointer is stored at sys+0x598. A second constructor body at `0x195294` has
no callers. The constructor takes eight arguments: `this`, the system config (sys+0x204),
sys+0x58c (the project manager), sys+0x588 (`PlayHeadManager`), sys+0x578 (`ClockManager`),
sys+0x5c8 (`Swing`), the metronome player's `IMetroPlayer` sub-object (or 0), and one more object
from the caller. The Sequencer keeps them at +0x1c0 (`PlayHeadManager`), +0x1c4 (`ClockManager`),
+0x1c8 (`Swing`) and +0x214 (`IMetroPlayer`). The class names of these four objects come from
their vptrs and are *likely* (only the worker derived them). Constructor defaults: +0x230 = 4.0,
+0x248 = 44,100.0, +0x270 = 0.25, +0x278 = 120.0.

**Block-timing fields (S-F003).**

| Offset | Type | Meaning | Written by |
|---|---|---|---|
| +0x248 | double | fs (ctor 44,100.0) | `prepareToPlay` |
| +0x250 | int | n, the block size (also copied into the receiver table) | `prepareToPlay` |
| +0x260 | double | n/(60·fs) | `prepareToPlay` |
| +0x278 | double | tempo copy in BPM, refreshed every block from `ClockManager` slot 11 (= `ClockManager`+0xd0); ctor 120.0 | `processBlock` |
| +0x258 | double | **L**, block length in QN. Not playing: (+0x260)·(+0x278) = n·BPM/(60·fs). Playing: `PlayHeadManager` slot 7 for head 0 | `processBlock` |
| +0x22c / +0x230 | int / double | step count N and pattern length N × 0.25 QN (see [step-timing-and-swing.md](step-timing-and-swing.md#pattern-length)) | `prepareToPlay`, `processBlock` tail, slot 143 |
| +0x1d0 | pointer | per-track receiver table (`new(0x284)`, E-F193) | ctor |
| +0x1d4 + 4t | `ITrack*` ×16 | one per track, written by `Sequencer_setTrack` `0x193570` | track construction |
| +0x1b8 | pointer | **one** pointer to the `SwitchableObject<prj::PatternData, 17>` | sys slot 55 |

There is **no per-track pattern pointer**. All pattern data is reached through +0x1b8
(absence of a per-track pointer is *likely*, not proven) (S-F003).

## Transport

### Play state (S-F004)

The play state is the int at **Sequencer+0x23c**. The code is `confirmed`; the meaning of the
values (0 = stopped, 1 = playing, 2 = paused) is *likely*.

| Entry | Effect on +0x23c | Side effects |
|---|---|---|
| Constructor `0x194b00` | → 0 | — |
| Transport slot 5 (stop) `0x198558` | → 0 | zeroes +0x268 and +0x280; resets the 16 retrigger records at +0x290 + 0x18·t to {0, 0, 0, −1}; `PlayHeadManager` slot 3 and slot 4 get (0, 0) |
| Transport slot 3 `0x19818c`, argument ≠ 0 | → 1 | — |
| Transport slot 3, argument 0 | 0 → 1, 1 → 2, 2 → 1 (play/pause toggle) | each transition: `PlayHeadManager` setState(0, new state). 1 → 2 also: head-0 setEnd(0, (+0x280)·0.25) and a call into every track (`ITrack` vt+0xc → vt+0x30 with 0) |

Every transition also notifies the transport listeners at +0x90 (count +0x98) with (old, new).
No writer of +0x23c outside the Sequencer was found in a 254-hit sweep, but the sweep cannot
follow pointers, so uniqueness is not proven (S-H018).

### Transport gating flags (S-F006)

The code is `confirmed`; the roles are *likely*.

- **+0x21a** (byte): set to 1 and 0 by primary slots 63/64 (the `ISceneEditListener` bodies
  `0x1962f8` / `0x19630c`). While it is set, `processBlock` returns at once. Nothing advances in
  the Sequencer during those blocks.
- **+0x238** (byte): set by slots 65/66 (the `IScenePatternSwitchListener` bodies `0x196320` /
  `0x196340`) when their arguments differ. `processBlock` then sets head 0 back to 0.0
  (`PlayHeadManager` slot 4), re-reads the head range and clears the byte. This is the
  position reset on a pattern or scene switch; see
  [patterns-scenes-arrangement.md](patterns-scenes-arrangement.md) (S-F047).

## Where the position lives (S-F005)

- **While playing (state 1)**, the Sequencer reads the block range of head 0 (start, end) from
  `PlayHeadManager` slot 6 (`0x1a8630`) and L from slot 7 (`0x1a8670`). It keeps them on the
  stack and stores no position into itself.
- **While not playing (state ≠ 1)**, the Sequencer free-runs its own position double +0x268:
  pos = fmod(pos + L, +0x230), with L = n·BPM/(60·fs). This was emulated with the device's own
  1.60 `libm` `fmod`, bit-exact.
- **Ownership:** the Sequencer owns the play state (and mirrors it into the `PlayHeadManager`
  on every transition). The `PlayHeadManager` owns the musical position while playing. The
  `ClockManager` owns the tempo (+0xd0), which the Sequencer copies to +0x278 every block.

## Who advances the position, and when (S-F007)

`PlayHeadManager::processBlock` (`0x1a75f8`, vtable slot 17; thunk `0x1a75f0` is slot 5 of its
`IAudioProcessor` vtable at `0x861368`) advances the position. `Sequencer::processBlock` only
reads head 0.

The clock runs from construction on. The `PlayHeadManager` constructor starts the clock
generator (run flag `FlexibleClockGenerator`+0x3a, through slot 5 `0x1a8434`), and no
`ClockManager` or `PlayHeadManager` code calls the stop slot. When head 0 goes from state 0 to 1
(play), the clock is reset to 0 QN, unless the reposition byte `PlayHeadManager`+0x330 was set
in the same block. So play starts at 0 unless the head was repositioned in the very block of the
start. How this maps to device behaviour is *likely*.

## The clock law (S-F008)

This is the per-block law for **internal sync**. In the order the code evaluates it:

```math
bpm = \operatorname{clamp}(tempo \pm nudge,\ 60,\ 220)
```

```math
spb = \big((1/bpm)\cdot 60.0\big)\cdot f_s,\qquad bps = 1.0/spb
```

```math
ppq_k = n\cdot bps + ppq_{k-1},\qquad d_k = ppq_k - ppq_{k-1}\ \ (0.0\ \text{if negative})
```

- **tempo** is the project tempo. The `ClockManager` (`processBlock` `0x1a5e28`) reads it through
  a pointer at +0xc0 and copies it to +0xd0. That raw value (250 stays 250) is what the Sequencer
  copies to +0x278. The tempo source and its setters are on [tempo.md](tempo.md).
- **nudge**: `Nudger_apply` `0x1a7140` adds or subtracts a constant 5.0 BPM while its nudge mode
  is up or down (0 = no nudge), then clamps to 60…220. That the mode follows the held nudge buttons
  is *likely* (see [tempo.md](tempo.md), S-F028). The clamped value goes to
  the `SimpleClockGenerator`'s `setBpm` (`0x1a54b0`) as a *pending* value. The generator applies
  it at the start of its next update (`0x1a5ae0`: +0x28 = bpm, +0x30 = 1/bpm), which the
  `PlayHeadManager` runs later in the same callback.
- **fs** is copied into `SimpleClockGenerator`+0x20 on every update from a `.data` double at
  `0xb70e40` (44,100.0). Every code literal that points there is a read. That fs never changes is
  *likely*; a write through a computed address is not excluded (S-H020).
- **n** is the sample count of the `PlayHeadManager`'s buffer, 64 on the device (E-F014).
- **ppq** is accumulated in `SimpleClockGenerator`+0x60 (`0x1a5d4c` / `0x1a5d64`). The
  `PlayHeadManager` takes d = after − before (`0x1a765c`) and clamps a negative d to 0.0
  (`0x1a7770`).
- The sync mode defaults to 4 (`0x1a6800`). Mode 4 takes the internal path. The external modes 1–3
  are not modelled (S-H016).

**Validity domain** of the bit-exact result: internal sync, generator loop off
(`SimpleClockGenerator`+0x98 = 0), n = 64, no nudge active. The model's "clock not running" branch
differs from the code (`0x1a448c`) and is not validated.

**Consequence: L is not n·BPM/(60·fs) while playing.** L is d_k, which differs from
n·BPM/(60·fs) by a few ulps: the two are equal in only 0–9 of 691 playing blocks per tested tempo,
and d_k takes 7–12 distinct values per tempo. A position computed from a block counter,
(64·m)·bps, differs from the accumulated one in 11,968–11,985 of 12,000 blocks. The absolute
drift after 12,000 blocks is at most 9.7e-12 QN (2.2e-7 samples). It is musically irrelevant, but
a model that does not accumulate will not be bit-exact.

## PlayHeadManager heads and the loop wrap (S-F009)

The `PlayHeadManager` keeps **18 heads**, i = 0…17. The Sequencer uses only head 0; the users of
heads 1–17 are unknown (S-H022).

| Field | Offset (head i) |
|---|---|
| block start | +0xa8 + 8i |
| block end | +0x138 + 8i |
| L | +0x1c8 + 8i |
| length (ctor 4.0) | +0x258 + 8i |
| state (slot 3 `0x1a85f0`) | +0x2e8 + 4i |
| reposition byte (slot 4 `0x1a85fc`) | +0x330 + i |

Per block, each head is updated from its state:

| Head state | start | L |
|---|---|---|
| 0 | 0 | 0 (and end = 0) |
| 1 (playing) | previous end | d |
| 2 (pause) | previous end | 0 |
| 3 | 0 | d |

Then (`0x1a7498`): end = start + L if start < 0, else **end = fmod(start + L, length)**.

That `fmod` **is the loop wrap**. The Sequencer sets head 0's length every block, after the
`PlayHeadManager` has run, through slot 2 `setLength(0, PatternData+0x28 × 0.25)` (`0x1a8768`,
called at `0x191314`), which recomputes the end at once. The pattern length source is described
on [step-timing-and-swing.md](step-timing-and-swing.md#pattern-length).

Two more head-0 outputs:

- **16th index.** +0x344 / +0x348 hold the 16th index of start and end:
  trunc(4·(x + 4k)) − 16k with k = +0x34c = 1. The Sequencer copies the start index into its
  +0x280 every block.
- **24-ppqn tick.** When start + L crosses a 1/24-QN boundary, head 0 calls slot 2 of the MIDI
  system-message sender (`PlayHeadManager`+0x94, `IMidiSysMsgSender`) with (1, 0), then latches
  for one block. The code is reproduced bit-exactly; that this is the **24-ppqn MIDI clock
  output** is *likely* (S-H016).

## Selecting the steps of a block (S-F010)

Three routines decide whether and where a step fires. All use Sequencer+0x230 as the length.

1. **Candidate window** (`0x19386c`). It reads head 0's end (`PlayHeadManager` slot 9 `0x1a8660`)
   and computes f = fmod(4·end, 1.0). If f < 0.5, the candidates are the step indices
   {i−1, i, i+1}, else {i, i+1, i+2}, where i is the current 16th index, wrapped modulo the step
   count. It returns the programmed `StepData` of those indices
   (PatternData+0x2c[t] + 0x98·s). **A step whose time leaves this window can never fire.** This
   matters for nudge and swing; the exact rule is on [nudge.md](nudge.md) (S-F023).
2. **In-block test** (`0x1936dc`, arguments pos, L, t, len): hit if pos ≤ t < pos + L. If
   len ≤ pos + L (the block crosses the loop end): hit if pos ≤ t < len, or t < pos + L − len.
   If len < pos (pattern shortened under the head): pos := fmod(pos, len) through the pointer,
   and no hit.
3. **Distance Δ** (`0x1937a0`): Δ = t + (len − pos) if pos > t, else t − pos.

The **sample offset** of a hit in the block is (E-F195):

```math
offset = \operatorname{clamp}\big(\operatorname{trunc}(n\cdot\Delta/L),\ 0,\ n-1\big)
```

(`0x191e4c`…`0x191e88`). In emulation all 14 pattern dispatches of the test pattern, including
the one in the loop-end block, landed at the predicted (block, offset). The edges of this formula
(when the clamps can act) are on
[step-timing-and-swing.md](step-timing-and-swing.md#offset-law-at-the-edges-s-f015) (S-F015).

## Order inside Sequencer::processBlock (S-F011)

While playing, `processBlock` (`0x191218`) does, in this order:

1. `PlayHeadManager` slot 2 setLength (head 0 = pattern length).
2. `PlayHeadManager` slot 6: head-0 range.
3. `ClockManager` slot 11: tempo copy to +0x278.
4. `PlayHeadManager` slot 10: 16th index to +0x280.
5. The state-1 branch (`0x1917f0`): `PlayHeadManager` slot 7 gives L.
6. Loop-start test (in-block test at `0x1918a8`).
7. **Pending realtime list** (count `0x190f58`, loop `0x19197c`).
8. **Pattern steps**: collect candidates (`0x19386c`) → per candidate, step time (`0x19401c`) →
   swing (`Swing` slot 4 `0x1a8968`) → in-block test → Δ → `processStep` (`0x19412c`) → dispatch
   (`0x199ae0`).
9. **Retrigger loop** (`0x1913e8`…`0x1915b8`), then a call to `0x1c3d38` on the +0x1cc object.
10. Tail (`0x1916cc`): step-count copy, `ThreadBox` bind (`0x504b58`), **task drain**
    (`0x504eec`).

This matches the order recorded by the effects research (E-F196). A realtime hit made on the
audio thread between blocks is queued and dispatched in the next block from the pending list, at
offset 0, before the pattern steps. Retrigger and realtime input are open (S-H013).

## 1.60 code map

| Address | What it is |
|---|---|
| `0x85e96c` | `Sequencer` typeinfo; vtables in the table above |
| `0x19484c` | `Sequencer` ctor (sole call `0x1bd138`, `new(0x1890)` at `0x1bd10c`) |
| `0x195294` | second ctor body, no callers |
| `0x191130` | `prepareToPlay` (primary slot 3) |
| `0x191218` | `processBlock` (primary slot 5) |
| `0x19818c` / `0x198558` | transport slot 3 (start / play-pause toggle) / slot 5 (stop) |
| `0x1963fc` / `0x19640c` | slot 116 get play state / slot 117 is playing (state == 1) |
| `0x1962f8` / `0x19630c` | set / clear the +0x21a gate |
| `0x196320` / `0x196340` | set the +0x238 switch byte |
| `0x193570` | `Sequencer_setTrack` |
| `0x19386c` | candidate window ("collect") |
| `0x1936dc` / `0x1937a0` | in-block test / Δ |
| `0x191e4c`–`0x191e88` | offset clamp inside `processBlock` |
| `0x190f58` / `0x19197c` | pending realtime count / loop |
| `0x19412c` / `0x199ae0` | `processStep` / receiver-table dispatch (E-F193) |
| `0x1a5e28` | `ClockManager::processBlock` (thunk `0x1a5e20`) |
| `0x1a6590` / `0x1a6800` | `ClockManager` ctor / Nudger and sync-mode setup |
| `0x1a6b28` | `ClockManager` slot 11: raw tempo (+0xd0) |
| `0x1a6e84` / `0x1a7140` | `Nudger` ctor / apply |
| `0x1a4998` / `0x1a444c` | `FlexibleClockGenerator` ctor / updatePlayHead |
| `0x1a5818` / `0x1a5be4` | `SimpleClockGenerator` ctor / updatePlayHead (accumulator) |
| `0x1a5ae0` / `0x1a54b0` / `0x1a543c` | generator applyPending / setBpm (pending) / reset position |
| `0x1a8308` | `PlayHeadManager` ctor |
| `0x1a75f8` | `PlayHeadManager::processBlock` (slot 17; thunk `0x1a75f0`) |
| `0x1a7498` | head end update (fmod wrap, 16th indices) |
| `0x1a8768` / `0x1a85f0` / `0x1a85fc` | `PlayHeadManager` slot 2 setLength / slot 3 setState / slot 4 setEnd |
| `0x1a8630` / `0x1a8670` / `0x1a8660` | slot 6 block range / slot 7 L / slot 9 end |
| `0x1b8a00` / `0x1b8aec` / `0x1b8c54` | `ProcessorChain` ctor / processBlock / insert (push_back) |
| `0xb70e40` | `.data` double fs = 44,100.0 |

## Known quirks

- **L while playing comes from the accumulated clock**, not from n·BPM/(60·fs). The difference
  is a few ulps per block, but it decides bit-exactness (S-F008).
- **The Sequencer's tempo copy is raw; the clock's tempo is clamped.** A project tempo of 250
  stays 250 at +0x278, while the clock runs at 220 (S-F008, S-F030).
- **Stopped is not frozen.** While not playing, the Sequencer free-runs its own position +0x268
  at the raw tempo (S-F005).
- **Play restarts at 0** on every 0 → 1 transition of head 0, unless the head was repositioned in
  the same block (S-F007).
- **Pause holds the head**: state 2 keeps start = previous end with L = 0. Entering pause also sets
  head 0's end to (+0x280)·0.25 (S-F004, S-F009).
- **A 3-step window**, not a time range, decides which steps are even tested. A step moved too far
  by nudge or swing is never played (S-F010, S-F023).

## Validation evidence

- **Object and fields** (S-F001–S-F003): the real constructor emulated with stand-in argument objects;
  the dump shows 1,570 of 1,572 words written and the nine vtable address points at the nine
  sub-object offsets. `prepareToPlay` and the `processBlock` prologue: 1,200 blocks × 4 tempos,
  bit-exact; the review re-ran it and got the identical report hash (`fdb3f23b…3941`).
- **Clock law** (S-F008): real `ClockManager`, `Nudger`, clock generators and `PlayHeadManager`, built
  by their real constructors, 4,900 blocks at 120 / 93.7 / 174 / 60.5 / 133.33 BPM, a 120 → 97.3
  change, a 250 → 220 clamp and a start/stop/restart/pause run. 0 mismatching blocks against
  `seq_clock.py`. Report hash `3333c0eb…dafb`, identical in the worker and review runs. The review
  also wrote its **own** clock re-implementation and predictor, which matched three further
  tempo/length cases (28/28, 38/38, 15/15 dispatches).
- **Loop wrap** (S-F009): lengths 1.0 / 3.0 / 3.25 / 4.0 QN × 3 tempos × 3,000 blocks, 47 blocks
  straddling the loop end, 0 mismatches. The review also shrank a 16-step pattern to 8 steps while
  the head was past the new end (174 BPM): matched block for block.
- **Window tests** (S-F010): the review decoded both helpers and its independent predictor matched
  81 of 81 dispatches.
- **Order** (S-F011): the real pre chain with the real `ClockManager`, `PlayHeadManager` and
  `Sequencer`, 892 playing blocks, all following the one order above; no dispatch outside these
  phases.
- **Refuted first guesses**: "processBlock advances the position by L" (it reads a position that
  the `PlayHeadManager` advanced); "L = n·BPM/(60·fs) while playing" (it is d_k); "the collect
  routine does not select by time" (it uses a window around the head); "the Sequencer holds
  per-track pattern pointers" (one pattern pointer).

## Unknowns

- External sync (modes 1–3), MIDI clock in and out (the 24-ppqn tick's meaning), and Song Position
  (S-H016).
- Writers of +0x23c and +0x268 outside the Sequencer (S-H018); the roles of +0x280, +0x1cc and the
  last constructor argument (S-H019).
- Whether fs (`0xb70e40`) is ever written at run time (S-H020).
- Clock side paths: a reset broadcast at `0x469324`, a `PlayHeadManager` status word, the offline
  `AudioRenderingManager::ClockSimulator`, the generator's loop mode (S-H021).
- The users of `PlayHeadManager` heads 1–17 (S-H022).
- The roles of the six pre-chain members that were not emulated.

## Model

[tools/seq/seq_clock.py](../../tools/seq/seq_clock.py): own code, no firmware bytes, standard
library only. Classes `SimpleClock` (the accumulator, with the pending `set_bpm` and `reset`),
`FlexClock`, `Nudger`, `ClockManagerModel` (tempo, pending setter, clamp), `PlayHeadModel`
(18 heads, states, `set_length`, `set_end`, fmod wrap, 16th indices, 24-ppqn tick) and `Chain`
(one block = `ClockManager` then `PlayHeadManager`). Helpers `in_block`, `delta` and
`sample_offset` implement S-F010. `SeqChain` adds the Sequencer-side length copy. The step
selection on top of it is [tools/seq/seq_steps.py](../../tools/seq/seq_steps.py)
([step-timing-and-swing.md](step-timing-and-swing.md)). Keep to the validity domain above:
internal sync, n = 64, no nudge active.
