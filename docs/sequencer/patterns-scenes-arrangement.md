# Patterns, scenes and arrangement

Part of [Sequencer in firmware 1.60](README.md). Findings S-F044–S-F048, with S-F007, S-F009,
S-F016, S-F031 and S-F035 for the surroundings, in the
[findings ledger](../../research-notes/S-sequencer/findings-ledger.md). Model:
[tools/seq/pattern_switch.py](../../tools/seq/pattern_switch.py) (uses
[tools/seq/seq_clock.py](../../tools/seq/seq_clock.py) and
[tools/seq/seq_steps.py](../../tools/seq/seq_steps.py)).

Scope: `EP085_Main_R` 1.60, 12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`.
Every address below is for this file only. See [DISCLAIMER.md](../../DISCLAIMER.md).

## Summary

This page covers the data above the step matrix, and how the 1.60 sequencer changes
it while playing: which pattern plays, how a scene or pattern change is queued and
released, where the play position goes at a change, and how an arrangement moves from
section to section. All five findings are **confirmed**: the switch path and the
arrangement advance are bit-exact against the real 1.60 code in emulation. They have not
been compared with recordings from an SP-16.

- **Scenes own patterns.** There are 16 scenes and each one owns its own 16 patterns,
  so there are 16 × 16 = 256 PatternData objects. A scene also selects all per-track
  data (track, playback, envelope, sequencer, LFO, MIDI, effect and routing settings).
  The playing pattern is **scenes[sceneIndex].patterns[patternIndex]**. A scene is not
  a pattern number (S-F044).
- **Switches are queued and released at a quantise point.** The project setting
  `patternQuantizeUnit` has five values: 1/16, beat, bar, pattern (the default) and off.
  A queued request is released in the first block in which play head 0 crosses a
  qualifying 16th, or the transport is stopped, or the setting is off. Beats and bars
  count from the **pattern start**, not from the transport start (S-F046).
- **The new pattern always restarts at step 0.** The position does not carry over. Old
  steps at the boundary are dropped. When the switch block contains the old pattern's
  loop end (always for the "pattern" setting and for section changes), **step 0 of the
  new pattern is dispatched twice** (S-F047). What the player makes of that is on
  [voice-triggering.md](voice-triggering.md) (S-F051).
- **An arrangement is a list of 8-byte sections** (scene, pattern, repeat, bpm). A
  section lasts **repeat × its pattern's length**. At the end of the last section the
  transport **stops** and section 0 is selected again. There is no loop (S-F045, S-F048).

The first guess for this area (hypothesis S-H010: "scenes select per-scene data, and
changes land at the pattern end or the bar") was **refuted in part**. What is true is
written above and below.

## Terms

| Short name | Object | Role here |
|---|---|---|
| PD | `prj::ProjectData` | project properties, including the two selection cells |
| CM | ClockManager | clock (see [clock-and-transport.md](clock-and-transport.md)) |
| PHM | PlayHeadManager | play heads; calls step listeners when head 0 crosses a 16th |
| SS | SectionSequencer | arrangement playback |
| SPM | ScenePatternManager | polls the switcher every block |
| — | ScenePatternSwitcher | holds and releases scene/pattern requests |
| — | Synchronizer | the quantise latch (a PHM step listener) |

## Where it sits

All of this runs on the audio thread, inside one block, in the pre-processing chain
order **CM → PHM → SS → SPM → Sequencer** (S-F007). So a quantise crossing, the release of
the request and the write of the selection cells all happen inside block *b*, before the
Sequencer runs in that block (S-F046).

```mermaid
flowchart TD
  REQ["Request: switcher slot 9 switchSceneAndPattern(s, p, q) 0x18bd94<br/>(slots 7 / 8 fill the other index from its cell)"] --> Q{"q?"}
  Q -- "q = 0" --> SS10
  Q -- "q = 1" --> PEND["pending +0x14 / +0x18 = (s, p)"]
  PHM["PHM 0x1a7498: head 0 crosses a 16th<br/>i = pattern-relative 16th index"] --> SYN["Synchronizer slot 2 0x18c1cc<br/>latch +9 if i qualifies"]
  PEND --> POLL["SPM processBlock 0x189384 → pollPending 0x18c058<br/>release if: Synchronizer disabled, or stopped,<br/>or unit = off, or latch set"]
  SYN --> POLL
  POLL --> SS10["slot 10 → switchSync 0x18bbb8<br/>write PD+0x64 sceneIndex, PD+0x68 patternIndex<br/>notify listeners; pending = (−1, −1)"]
  SS10 --> SEQ["Sequencer listener 0x196320 / 0x196340<br/>sets +0x238 if (scene, pattern) changed"]
  SEQ --> PB["Sequencer processBlock (same block)<br/>head-0 length = new N · 0.25; setEnd(0, 0.0)"]
  PB --> NEXT["Next block starts at head 0.0"]
```

The step matrix itself (the `Steps` blob, record layout and locks) is on
[stepdata-and-locks.md](stepdata-and-locks.md). The pattern length (4…64 steps, default
16) is on [step-timing-and-swing.md](step-timing-and-swing.md) (S-F016). Scene tempo is on
[tempo.md](tempo.md) (S-F031).

## Data model

### Counts

The application config (0x60 bytes at AudioSystem+0x204, built at `0x5713fc`) holds the
counts. The switcher checks its requests against +8 and +0x10 (S-F044).

| Config field | Meaning | Value |
|---|---|---|
| +0x8 | `numberOfScenes` | 16 |
| +0xc | tracks | 16 |
| +0x10 | `numberOfPatternsPerScene` | 16 |
| +0x18 | sections | 999 |
| +0x1c / +0x20 / +0x24 | step count min / default / max | 4 / 16 / 64 |

### Selection cells and other `ProjectData` properties

These are project properties, saved with the project. The node and field names match
the project file (see [project-format.md](../project-format.md), node `ProjectData`).

| Property | Type | Offset | Notes |
|---|---|---|---|
| `bPlayArrangement` | u8 | PD+0x45 | arrangement mode on/off |
| `patternQuantizeUnit` | Fraction&lt;u16&gt; | PD+0x58 / +0x5a | quantise setting, see [below](#the-quantise-rule) |
| `padQuantizeUnit` | Fraction&lt;u16&gt; | PD+0x5c / +0x5e | pad quantise; not examined here |
| `sceneIndex` | int | PD+0x64 | the scene cell |
| `patternIndex` | int | PD+0x68 | the pattern cell |

The ScenePatternManager constructor (`0x18a144`) stores &PD+0x64 and &PD+0x68 at
SPM+0x90 / +0x94 and hands them to the switcher. The Sequencer's pattern index read
`[+0xb4]+0x68` (S-F003) is PD.patternIndex. The list of ArrangementData objects is at
PD+0x7c (S-F045).

### Scenes own patterns: the 17-slot containers

The ScenePatternDataSet (constructor `0x183504`) holds an array of 16
`SceneSwitchable<PatternData>` objects (0xb8 bytes each, vtable `0x859c60`), indexed by
**patternIndex**. Each one holds (S-F044):

| Offset | Content |
|---|---|
| +0x8 | pointer to the **scene cell** (PD+0x64) |
| +0xc + 4·s | scene *s*'s PatternData for this pattern number (s = 0…15, plus slot 16) |
| +0x50 + 4·s | slot map (identity, except for the dummy, below) |

`getStepMatrix` (`0x182e20`) takes obj = array[pattern], then slot = map[scene], then
PatternData = obj[+0xc + 4·slot], and returns its step-matrix object at +0x24. The
Sequencer reaches the array through its +0x1b8 (= set+0x78).

Every per-track `SwitchableObject` built in `0x183504` (Track, Playback, AmpEnvelope,
Slice, Scale, ScaleMidi, Sequencer, Lfo, MidiTrack, Effect, Routing, Scene, Pattern)
takes the **scene** cell. The pattern cell is only used by the pattern array. So
changing the scene changes every per-track setting **and** the set of 16 patterns
(S-F044).

**The 17th slot** is a dummy. An extra SceneData is built first (at set+0x1c) and its
patterns fill slot 16. `setToReferToDummy(on, i)` (`0x186d48`) sets map[i] = 16 when
on and map[i] = i when off. What the dummy is used for is a `guess` (S-H036).

### SceneData

| Property | Type | Offset | Default / reset |
|---|---|---|---|
| `colourIndex` | int | +0x24 | −1 |
| `name` | juce::String | +0x28 | not read |
| `bpm` | double | +0x30 | 0.0 (S-F031: a scene BPM sets the project tempo) |

SceneData init (`0x35de70`) builds the per-track objects and 16 PatternData objects
inline (`new 0x4c` at `0x35dfb0`, vtable `0x8b2b10`, step matrix built by `0x353bc4` at
`0x35e068`). **Correction:** earlier notes (S-F016) called `0x35de70` a "PatternData
constructor". It is the SceneData content init that contains the PatternData
construction. S-F016's PatternData facts are unchanged (S-F044).

### PatternData

PatternData has **no property descriptor** (S-F044). It is saved as the binary `Steps`
blob (S-F035, see [stepdata-and-locks.md](stepdata-and-locks.md)) plus its length:

| Offset | Content |
|---|---|
| +0x24 | step-matrix object (built by `0x353bc4`), returned by `getStepMatrix` |
| +0x28 | length in steps, u8, 4…64, default 16 (S-F016) |
| +0x2c | the 16 per-track step arrays (S-F016) |

Note on the project file: the tree in [project-format.md](../project-format.md#the-project-tree-confirmed-schema)
shows `PatternData × 4` under each `SceneData`. That tree comes from a test project and
a 1.50 schema. The 1.60 code builds **16** PatternData per scene (S-F044). How many
PatternData nodes a 1.60 project file stores was not checked here.

### ArrangementData and the section record

ArrangementData (vtable `0x8b2ba0`) has one property and one binary blob (S-F045):

| Field | Type | Offset | Notes |
|---|---|---|---|
| `length` | int | +0x2c | number of sections; reset (`0x35f07c`) → 0 |
| `Sections` | binary blob | record array +0x24, capacity +0x28 | loaded by `0x357244` |

SS+0xac points to the PD+0x7c list of ArrangementData, and SS+0xb0 selects one. How
many arrangements exist was not established (S-H037).

**Section record, 8 bytes** (writer `insertSectionSequence` `0x18cdfc`, reader
`selectSection` `0x18e9e0`):

| Byte | Field | Type | Notes |
|---|---|---|---|
| 0 | scene | u8 | 0…15 (UI range) |
| 1 | pattern | u8 | |
| 2 | repeat | u8 | 1…32, default 1 (UI range); the writer stores 0 as 1 |
| 3 | pad | u8 | |
| 4–7 | bpm | f32 | writer: tenths / 10 if > 0, else 0.0; UI range 60.0…220.0 (tenths 600…2200) |

The writer shifts the later records up, and it refuses to insert while
`bPlayArrangement` is on and the transport is playing.

The 0…999 section count (`cmp #0x3e8` at `0x34958c`) and the 1…32 repeat count (at
`0x3496a4`) are **range assertions in the UI parameter spec**, not clamps on the data
path. Whether loading a `Sections` blob clamps the count or the repeat byte was not
shown (S-H035).

This matches the "song arrangement" blob in
[project-format.md](../project-format.md#arrangementdatasections--song-arrangement-structure-only),
which inflates to 999 × 8-byte records whose meaning was open there. That page's default
record (int32 `65536`, int32 `0`) reads, with the layout above, as scene 0, pattern 0,
repeat 1, bpm 0.0. That reading is an inference from the two sources; it was not tested
on a file.

## The switch path

**Request** (S-F046). ScenePatternSwitcher slot 9 `switchSceneAndPattern(s, p, q)`
(`0x18bd94`). Slots 7 and 8 (switchScene / switchPattern) call it with the other index
read from its current cell. Called off the switcher's thread, it re-posts itself as an
async task. On the switcher's thread:

- q = 0: switch now (slot 10 → switchSync).
- q = 1: store the request as pending at +0x14 / +0x18; a −1 is replaced by the current
  cell.

**Release.** SPM processBlock (`0x189384`) calls pollPending (`0x18c058`) every block. It
releases the pending request if any of these holds:

- the Synchronizer is disabled (+0x10 = 0);
- the transport is not playing (+8 = 0);
- the quantise unit is index 4 ("off");
- the latch +9 is set.

The latch is cleared at every poll, whether or not it was used.

**switchSync** (`0x18bbb8`) writes PD+0x64 and PD+0x68, notifies the listeners (vt+0xc
when the scene changed, vt+0x14 when it did not), and clears pending to (−1, −1). The
Sequencer's listener slots (`0x196320` / `0x196340`) set the switch flag +0x238 when
(scene, pattern) differ.

### The quantise rule

`patternQuantizeUnit` (PD+0x58) is stored as a fraction of beats. The five values come
from a table at `0xf62068` (filled by the static initialiser `0x6cb20`); the default is
index 3 (`0x34e9f0`). The setter is switcher slot 4 (`0x18af0c`). The names are `likely`;
the behaviour is `confirmed` (S-F046).

| Index | Fraction (beats) | Name (`likely`) | Latches when head 0 crosses into 16th *i* with |
|---|---|---|---|
| 0 | 1/4 | 1/16 | any *i* |
| 1 | 1/1 | beat | *i* ≡ 0 (mod 4) |
| 2 | 4/1 | bar | *i* ≡ 0 (mod 16) |
| 3 | 16/1 | pattern (**default**) | *i* = 0 (loop wrap) |
| 4 | 0/1 | off | always (and pollPending releases anyway) |

The latch is set by Synchronizer slot 2 (`0x18c1cc`), called by PHM (`0x1a7498`) when
head 0 crosses into a new 16th. The index it gets is taken from the **wrapped,
pattern-relative** position:

```math
i = \operatorname{trunc}(4\cdot pos), \qquad pos = \text{head-0 position modulo the old pattern length (quarter notes)}
```

**Rule** (S-F046): a request queued before block *q* is executed in the first block
*b* ≥ *q* in which the transport is stopped, or the unit is off, or head 0 crosses a
qualifying 16th. Two consequences:

- Beats and bars count from the pattern start. A 5-step pattern latches "beat" at
  *i* = 0 and 4.
- For patterns of 16 steps or fewer, "bar" is the same as "pattern".

A switch therefore never lands at an arbitrary position: it is released in a block
that contains a 16th boundary, or in the next block when the request is unquantised,
the unit is off or the transport is stopped.

## Play position at a switch (S-F047)

In the switch block *b* the Sequencer:

1. sets PHM head-0 length to the new N · 0.25 (at `0x191314`);
2. because +0x238 is set, calls PHM slot 4 setEnd(0, 0.0) (at `0x1917cc`);
3. collects steps with the switch window ({i−1, i, 0} or {i, 0, 1}), while the in-block
   test still uses the **old** length (+0x230), and clears +0x238.

**The next block starts at head 0.0** (232 of 232 playing cases). The new pattern
restarts from step 0. No old-pattern step is dispatched in the switch block (0 of 232);
steps of the old pattern at the boundary are dropped.

| Switch block | What is dispatched |
|---|---|
| not the old loop-end block | new step 0 once, at offset 0 of block *b*+1, i.e. 64 − (boundary offset) samples after the boundary |
| contains the old loop end | new step 0 **twice**: at the wrap offset in block *b*, and at offset 0 of block *b*+1 |

The double step 0 happened in 115 of the 232 playing cases. By unit: pattern 56/56, bar
45/56, beat 11/40, 1/16 3/40, off 0/40. It is always the case for "pattern" and for
section advances. At the player, the two dispatches give **two onsets only if the wrap
offset is 19 or less**; see [voice-triggering.md](voice-triggering.md#several-triggers-on-one-track-s-f051)
(S-F051).

**Unquantised request** (q = 0): the cells are written at the call, the head is reset in
the next block, and new step 0 is dispatched at offset 0 of the block after that (28 of
28 cases).

## Arrangement advance (S-F048)

The SectionSequencer's step listener (`0x18ed5c`, on the PHM step-listener list) counts
only **i = 0 (the pattern loop wrap) while playing**, and only when `bPlayArrangement`
is on.

- **Not the last section:** decrement the u8 repeat counter SS+0xc0 (loaded from the
  record by selectSection). A deferred jump (SS+0xbc ≥ 0, set by setCurrentSectionIndex
  `0x18eb90`) is taken at that wrap at once. Otherwise, when the counter reaches 0,
  selectSection(current + 1).
- **Last section:** decrement; return while the counter is not 0. Only then take the
  deferred jump if there is one, otherwise **stop** (transport slot 4 `0x1983a8` → stop
  body `0x198558`). The stop's transport event sets SS+0xb4 = 0 and calls selectSection(0)
  (at `0x18f0c0`). So on the last section a deferred jump waits until the repeats are
  used up.

So a section lasts **repeat × its pattern's length**, and the end of the arrangement
stops the transport and re-selects section 0.

selectSection switches through slot 10 (immediately), so a section change has the same
head reset and, being at a loop wrap, the same **double step 0** as a pattern switch
(all 9 advances checked on one list at 120 BPM). selectSection also sends the section's
bpm to the clock if (int)(bpm · 10) ≥ 600 and the transport is playing (S-F031).

Starting the transport with arrangement mode on selects the current (or pending, SS+0xb4)
section at once (emulated). A section count of 0 stops at once (static only).

## 1.60 addresses

| Address | Name (research label) | Role |
|---|---|---|
| `0x5713fc` | — | builds the application config with the counts |
| `0x183504` | ScenePatternDataSet ctor | builds the 17-slot containers |
| `0x182e20` | ScenePatternDataSet getStepMatrix | scenes[scene].patterns[pattern] → step matrix |
| `0x186d48` | SwitchableObject&lt;PatternData&gt; setToReferToDummy | map slot to 16 or back |
| `0x35de70` | SceneData init (tracks and patterns) | builds per-track objects and 16 PatternData |
| `0x353bc4` | — | builds the step-matrix object at PatternData+0x24 |
| `0x18a144` | ScenePatternManager ctor | hands the cell pointers to the switcher |
| `0x189384` | ScenePatternManager processBlock | calls pollPending every block |
| `0x18b8bc` | ScenePatternSwitcher ctor | |
| `0x18af0c` | switcher slot 4 setQuantizeUnit | writes `patternQuantizeUnit` |
| `0x18bd94` | switcher slot 9 switchSceneAndPattern | the request |
| `0x18bd20` | switcher slot 10 (immediate) | |
| `0x18bbb8` | switchSync | writes the cells, notifies, clears pending |
| `0x18c058` | pollPending | release test |
| `0x18b974` | makeSynchronizer | builds the Synchronizer |
| `0x18c1cc` | Synchronizer slot 2 onStep16 | quantise latch |
| `0x18c198` | Synchronizer slot 3 onTransportState | playing flag |
| `0x6cb20` | static initialiser | fills the quantise table `0xf62068` |
| `0x34e9f0` | — | default quantise index (3) |
| `0x34ea54` / `0x34e9f8` | fractionToIndex / indexToFraction | quantise table lookups |
| `0x1a7498` | PHM 16th crossing | calls the step listeners for head 0 |
| `0x196320` / `0x196340` | Sequencer switch listener slots | set +0x238 |
| `0x191314` / `0x1917cc` | inside Sequencer processBlock | new head-0 length / setEnd(0, 0.0) |
| `0x18cdfc` | SectionSequencer insertSectionSequence | section record writer |
| `0x18e9e0` | SectionSequencer selectSection | section record reader, immediate switch |
| `0x18ed5c` | SectionSequencer onStep16 | arrangement advance |
| `0x18eb90` | SectionSequencer setCurrentSectionIndex | deferred jump |
| `0x18eea0` | SectionSequencer transport listener | start / stop handling |
| `0x18c78c` | SectionSequencer processBlock | |
| `0x357244` | — | `Sections` blob load |
| `0x35f07c` | — | ArrangementData reset |
| `0x1983a8` / `0x198558` | Sequencer transport slot 4 / stop body | stop at arrangement end |

## Quirks and edge cases

- **Double step 0** at every loop-end switch and every section advance (S-F047). See
  [voice-triggering.md](voice-triggering.md) for what the player does with it.
- **Old steps at the boundary are dropped,** and when the switch block is not the loop-end
  block, new step 0 comes at the next block start, up to 64 samples after the boundary.
- **"Bar" equals "pattern"** for patterns of 16 steps or fewer, and beats count from the
  pattern start (S-F046).
- **The arrangement does not loop.** Its end stops the transport and selects section 0
  (S-F048).
- **One-time boot quirk** (S-F048): a static at `0xb78e68` (initially −1, written only by
  `0x18ed5c`) makes the first i = 0 notification after boot not count, unless a non-zero
  notification came first. Code `confirmed`; whether it matters on the device is a
  `guess`.
- **UI ranges are not load clamps** (S-F045). Incidental, `guess`, not tested: because the
  repeat counter is a u8 decremented before the zero test, a stored repeat of 0 would play
  256 passes (S-H035).
- Incidental, `likely`, not promoted: a section advance (selectSection → switchSync)
  discards a queued user request, because switchSync clears pending (S-H037).

## Validation evidence

- **Static** (S-F044): 93 instruction assertions plus a property-descriptor census, all
  re-read by the reviewer. Report sha256 `a72340a7…e6e7`; the review re-run gave the
  same hash.
- **Switch path and quantise rule** (S-F046), emulation E1: the real switcher,
  Synchronizer, SPM processBlock, PHM and Sequencer, run in the real chain order. 272
  requests (244 queued) over 16 sessions: 5 quantise units × 2 tempos (120 and 93.7
  BPM) with patterns of 8, 12, 5 and 16 steps in two scenes, units "bar" and "pattern"
  at 120 and 174 BPM with 40- and 64-step patterns, and 2 stopped-transport sessions.
  848,760 blocks and 14,346 dispatches, all bit-identical to the model (block, pattern,
  track, step, type, offset, and every block's head-0 start, end and length).
- **Play position** (S-F047): head 0.0 after the switch in 232 of 232 playing cases; double
  step 0 in 115 of 232.
- **Arrangement** (S-F048), emulation E2: 3 section lists (10, 24 and 6 sections, repeats
  1–4, two scenes, a restart after the end and a deferred jump) × 2 tempos (120 and
  133.33 BPM). 79,495 blocks, 94 selectSection events and 1,770 dispatches, all
  bit-identical to the model.
- **Refuted alternatives** (E3, each wrong in every session where it predicts
  differently): the position continues across a switch (14 of 14 sessions); the quantise
  setting is ignored (8 of 14); the latch is consumed one block later (12 of 14); "bar"
  is the pattern start (2 of 4).
- **Stand-ins.** ProjectData cells, PatternData objects, the container layout and the
  quantise table were laid out by hand as the real constructors build them (the
  constructors use ValueTree and were not emulated). Two switcher listeners were missing
  from the rig; the review identified them as LiveSampling (both slots do nothing,
  `confirmed`) and the undo manager (async bookkeeping only, `likely`), so neither can
  change the timing. Scene side effects through SPM (scene BPM) were not exercised.

## Unknowns

- Who calls switcher slot 9 on the device (the UI scene/pattern pads), and with which q
  (S-H028; `likely` q = 1).
- Whether loading a `Sections` blob clamps the section count or the repeat byte (S-H035).
- What the dummy 17th slot is used for, and the class of the 16 per-track 0x80-byte
  objects built in SceneData init (S-H036).
- How many ArrangementData objects exist and who sets SS+0xb0; whether a section advance
  really discards a queued request (S-H037).
- The quantise value names are `likely`, not confirmed.
- How many PatternData nodes a 1.60 project file stores (the published file tree shows
  4 per scene; the 1.60 code builds 16).

## Model

[tools/seq/pattern_switch.py](../../tools/seq/pattern_switch.py): own code, no firmware
bytes, pure Python. It builds on [seq_clock.py](../../tools/seq/seq_clock.py) (clock and
PlayHeadManager) and [seq_steps.py](../../tools/seq/seq_steps.py) (the Sequencer step
path), and never reads emulator state.

- `QUANT_FRACTIONS`, `QUANT_DEFAULT`: the five quantise values and the default index.
- `quant_latches(unit, idx)`: the Synchronizer latch test.
- `Synchronizer`: the latch, with `on_step` and `on_transport`.
- `SwitchModel`: patterns as a dictionary keyed by (scene, pattern), an optional
  arrangement as a list of (scene, pattern, repeat, bpm), and `bPlayArrangement`. Methods
  `slot9`, `slot10`, `set_unit`, `poll`, `switch_sync`, `select_section`, `start`,
  `stop` and `block` (one audio block in the real chain order).

Not modelled: the scene BPM and the SectionSequencer's other side calls on transport
events, and anything beyond what the real-code runs above covered. The harness that
checked it against the 1.60 code is `H010_pattern_scene.py` in
[tools/seq/verify/](../../tools/seq/verify/) (reference only; it needs your own copy of
the 1.60 application and an emulator).
