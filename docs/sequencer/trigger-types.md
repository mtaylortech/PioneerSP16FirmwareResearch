# Trigger types (`StepData +8`)

Part of [Sequencer in firmware 1.60](README.md). Findings S-F041–S-F043 in the
[sequencer findings ledger](../../research-notes/S-sequencer/findings-ledger.md), with
S-F032, S-F036 and S-F049–S-F051 for the surroundings and E-F193–E-F197 from the
[effects findings ledger](../../research-notes/F-effects/findings-ledger.md). Model:
[tools/seq/trigtypes.py](../../tools/seq/trigtypes.py) (uses
[stepdata.py](../../tools/seq/stepdata.py) and [paramlocks.py](../../tools/seq/paramlocks.py)).

**Scope: firmware 1.60 only.** Every address is a virtual address in `EP085_Main_R` 1.60,
12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`.
No firmware bytes, disassembly or decompiled code are reproduced here. Read
[DISCLAIMER.md](../../DISCLAIMER.md) first.

## Summary

Every step record carries a trigger type at `+8` ([stepdata-and-locks.md](stepdata-and-locks.md)).
`checkValidity` keeps **seven values: 0, 8, 9, 10, 11, 12 and 15**; anything else becomes 15
(S-F032). The firmware calls the enum `TriggerType`.

- **The type is not a clean bit-flag set** (S-F041). The player-parameter manager and
  processStep read bits (8, 4, 1, and `t == 0`); the LFO, the FX managers and the MIDI
  formatter compare for equality with 15 or 11.
- **1.60 code produces only 15, 8 and 0** (S-F042). 15 comes from pads, MIDI input,
  recording, default steps and retrigger repeats; 8 from realtime parameter hold/reset
  (and, for the FX managers only, from mute); 0 from pad/note release and the MIDI-track
  note-off. **Types 9, 10, 11 and 12 reach playback only from stored step data** (project
  files). No 1.60 code path that writes them was found.
- **Behaviour per type is bit-exact at the receiver layer** (S-F043, 6,300 real-code cases, 0
  mismatches). 15 = FULL (voice start, LFO and FX trigger, MIDI note); 11 = HALF (locks,
  envelope-only retrigger with `bRetriggerMode`, LFO only in "Full & Half" mode, FX
  trigger, no MIDI note); 8 = PARAM (locks only); 0 = RELEASE / note-off. Type 12 behaves
  like 15 without LFO, FX or MIDI note; type 9 like 11 at the player and like 8
  everywhere else; **type 10 is identical to 8 at every playback consumer**. The names
  FULL / HALF / PARAM / RELEASE are `likely`; names for 12 and 9 are `guess`.

This corrects one effects-side label: E-F194's "0 = no trigger" is wrong; type 0 is a
release / note-off (S-F043).

## Where it sits

```mermaid
flowchart TD
  FILE["Project file (header copied verbatim)"] --> M["Step matrix: StepData +8"]
  S80["Sequencer slot 80 setStepSequenceDataTriggerType<br/>(no caller outside its own task)"] --> M
  M --> C["collect 0x19386c (programmed steps)"] --> PS
  R15["triggerSoundInternal 0x16b768 → 15"] --> RT
  R8["resetParameters / holdParameters → 8"] --> RT
  R0["stopSound 0x16bbd4 → 0"] --> RT
  RT["setRealTimeSequenceData 0x1901b8<br/>t == 0, t == 8"] --> PS
  RP["retrigger repeats (processBlock) → 15"] --> PS
  N0["MIDI-track note-off (processBlock) → 0"] --> PS
  PS["processStep 0x19412c<br/>t == 0, bit 4"] --> D["Dispatcher 0x199ae0<br/>no test; FX managers get 8 when muted"]
  D --> PPM["PPM latch → apply 0x15f5cc<br/>t == 0, bits 8 / 4 / 1"]
  D --> LFO["LfoProcessor 0x13163c<br/>bit 2 gate, == 15, == 11"]
  D --> FX["InsertFxParameterManager 0x1263f4<br/>== 11 or == 15"]
  D --> MF["MidiTrackOutputFormatter 0x14bdf4<br/>== 0, == 15"]
  D --> TU["TrackUnit 0x1c7a68<br/>never read"]
```

The dispatcher, the receiver table and what the player does with a trigger are described
in [voice-triggering.md](voice-triggering.md). The FX side (Ducker triggers) is in
[docs/effects/ducker.md](../effects/ducker.md) (E-F193–E-F197).

## The seven valid types as bits

| Type | Binary | bit 8 | bit 4 | bit 2 | bit 1 |
|---|---|---|---|---|---|
| 0 | 0000 | | | | |
| 8 | 1000 | ✓ | | | |
| 9 | 1001 | ✓ | | | ✓ |
| 10 | 1010 | ✓ | | ✓ | |
| 11 | 1011 | ✓ | | ✓ | ✓ |
| 12 | 1100 | ✓ | ✓ | | |
| 15 | 1111 | ✓ | ✓ | ✓ | ✓ |

Bit meanings where a consumer reads bits (S-F041):

- **bit 8** (PPM apply): apply the locked pitch / attack / hold / release.
- **bit 4** (PPM apply, processStep): voice start; start a retrigger record.
- **bit 1** (PPM apply): envelope-only retrigger, if bit 4 is clear and AmpEnvelopeData
  `bRetriggerMode` is set.
- **bit 2** (LFO): only a gate in front of its `== 15` / `== 11` tests. Bit 2 alone (type
  10) does nothing there.

## Consumers and the tests they apply (S-F041)

On the step path the type is loaded at five sites only: `0x1903dc` and `0x190b9c`
(setRealTimeSequenceData `0x1901b8`), `0x190e88` (slot 109), `0x194140` (processStep
`0x19412c`) and `0x199b00` (dispatcher `0x199ae0`). Collect and stepTime never read it.
Inside the StepData code the type is only copied, compared for equality (isSameTrigger)
or masked (checkValidity).

| Consumer | Address | Test on the type | What it does |
|---|---|---|---|
| Dispatcher | `0x199ae0` | none | passes the type to every receiver; the FX managers get **8** when the track is muted (E-F194) |
| processStep | `0x19412c` | `t == 0`, bit 4 | 0 → clear the track's retrigger record (`+0x290+0x18t`); bit 4 (12, 15) → start a record, copy the step to `+0xd90+0xa0t`; other non-zero types → re-arm a running count. Every non-zero type refreshes the interval |
| PPM latch, slot 3 | `0x1565f8` | none | stores the type (+0x2c4) |
| PPM apply | `0x15f5cc` | `t == 0`, bit 8, bit 4, bit 1 | 0 → PlayerUnit release `0x16392c(off, 1)`; bit 8 → locked pitch / attack / hold / release; bit 4 → voice start `0x15edec` (start, end, loop, `0x1637c8(off)`, amp trigger `0x1641a4(off, 1)`); bit 1 without bit 4, with `bRetriggerMode` → default envelope values + volume + `0x1641a4(off, 0)` |
| LfoProcessor slot 2 | `0x13163c` | bit 2 gate, then `== 15` / `== 11` | +0x14c = (t == 15); retrigger on 15 (both trigger-on modes) or 11 (trigger-on mode 1, "Full & Half Trigger") |
| MidiTrackOutputFormatter slot 2 | `0x14bdf4` | `== 0`, `== 15` | 0 → note-off request (+0x92 = 1); ≠ 15 → no note (+0x94 = 1); 15 → note |
| InsertFxParameterManager slot 2 | `0x1263f4` | `== 11 \|\| == 15` | 11/15 → processor slot 54 (Ducker trigger, E-F197); every type sets +0x86 = 1, +0x88 = offset |
| TrackUnit slot 2 | `0x1c7a68` | never read | clears the three useAlt bytes for every type |
| setRealTimeSequenceData | `0x1901b8` | `== 0`, `== 8` (2×) | 0 = release, accepted only on MIDI tracks or when ITrack vt+0x38 == 1; 8 does not overwrite a stored 15 and is not added to the held list |
| Sequencer slot 109 | `0x190e64` | `== 15` | 15 → the step's pitch lock becomes the per-track base `+0x1790+4t`; other types offset from that base |
| UI colour / LED / edit index | `0x3115c4` / `0x31166c` / `0x2fb874` | `== 15`, `== 11`, `== 8` | 15/11/8 → distinct values; 0/9/10/12 shown as an empty step (colour, LED) or as FULL (edit index) |

**No 1.60 code compares the type with 9, 10 or 12** (scan of immediate-operand compares and
jump tables). A compare against a constant held in a register, or a computed call, would
escape the scan (`likely` absent).

## Producers (S-F042)

- **StepData(type) constructor `0x350600`: all 125 direct calls resolved.** They pass:
  - **15**: pads and MIDI realtime hits (`RealtimeTriggerHandler::triggerSoundInternal`
    `0x16b768`, which stores no other type after construction), recording, default steps.
  - **8**: `RealtimeTriggerHandler` resetParameters `0x16b030` and holdParameters (sites
    `0x16c1a0` / `0x16c524`).
  - **0**: `RealtimeTriggerHandler::stopSound` `0x16bbd4` (site `0x16bdac`);
    processBlock's static StepData(0) (site `0x1920a4`), used for the MIDI-track note-off
    (processStep call at `0x191ca0`); an unused local in the stop slot `0x198558`.
- **Retrigger repeats are dispatched as type 15** (processBlock, `0x191554`), whatever the
  source step's type. So the repeats of a type-12 step are FULL.
- **Mute substitutes 8 for the FX managers only** (E-F194).
- **Slot 80 `0x19bfc4` = `Sequencer::setStepSequenceDataTriggerType(int, int, TriggerType)`**
  (task RTTI string `0x860298`) is the only store of a type into the step matrix. It is
  referenced only by the primary vtable (slot 80) and by the thunk `0x19bfbc`
  (step-editor interface entry 9, +0x24). The only vt+0x140 call is its own task run at
  `0x19a714`. At all 99 places where the UI fetches the step-editor interface, the pointer
  is used at 17 offsets, none of them +0x24, +0x28 or +0x8, and it never escapes to memory.
  The UI reads the type directly from the step (`+8`).
- The project file readers copy the header verbatim, and checkValidity keeps 9–12.

So **types 9, 10, 11 and 12 reach playback only from stored step data**. One accessor (a
ViewDispatcher getter returning `[this+0x98]+0x84`) was not followed (S-H034, deferred,
`likely` unrelated). That older firmware or projects created HALF steps is `guess`.

## Per-type behaviour (S-F043)

`confirmed` at the receiver layer (bit-exact, see Validation). Names `likely` / `guess` as
marked.

| Type | Name | Sample track (PPM) | LFO | FX managers (Ducker) | MIDI track | processStep / retrigger |
|---|---|---|---|---|---|---|
| 15 | **FULL** (`likely`) | voice start: sample start / end / loop, pitch at start, voice start `0x1637c8`, amp trigger `0x1641a4(off, 1)` | retrigger in both trigger-on modes; +0x14c = 1 | trigger | note | starts a retrigger record; repeats are 15 |
| 11 | **HALF** (`likely`) | locks; with `bRetriggerMode` an envelope-only amp trigger `0x1641a4(off, 0)` with default envelope values | retrigger only in "Full & Half Trigger" mode | trigger | no note | re-arms a running retrigger count |
| 8 | **PARAM** (`likely`) | locks only (pitch as pitch change) | none | no | no note | re-arms a running count |
| 0 | **RELEASE / note-off** (`likely` name) | release `0x16392c(off, 1)` | none | no | note-off request (+0x92) | clears the track's retrigger record |
| 12 | unnamed (`guess`: voice start without LFO/FX/note) | = 15 | none | no | no note | = 15 (starts a record; repeats are 15) |
| 9 | unnamed (`guess`: PARAM + envelope retrigger) | = 11 | none | no | no note | = 8 |
| 10 | unnamed; **= PARAM** | = 8 | none | no | no note | = 8 |

- **10 ≡ 8 at every playback consumer** (`confirmed`, real-code differential: 0
  differences in 700 cases). Only the UI helpers and setRealTimeSequenceData's `== 8`
  tests tell them apart, and only 0, 8 and 15 ever reach setRealTimeSequenceData, so
  the latter is a difference that never happens.
- Differential summary (same inputs, type replaced): 9 vs 8 differ only in PPM apply with
  `bRetriggerMode`; 11 vs 9 differ at the LFO and the FX managers; 12 vs 15 differ at the
  LFO, the FX managers and MIDI; 0 vs 8 differ at the PPM and MIDI.
- **What the player then does** (S-F050, [voice-triggering.md](voice-triggering.md)): a FULL
  (15, 12) is heard 44 samples after its dispatched offset; HALF (11) / 9 retrigger the
  Amplifier only with `bRetriggerMode` and a sounding voice, otherwise they do nothing
  (= 8 / 10); RELEASE (0) releases only from attack or hold and is dropped while the voice
  is closing. Several triggers on one track in one block: the last dispatch wins (S-F051).
- **Ducker**: ducks on every FULL or HALF trigger of its source track (E-F197); a muted
  track never ducks because the managers get 8 (E-F194). See
  [docs/effects/ducker.md](../effects/ducker.md).

### Names

There are no firmware strings for the step-type values. FULL = 15 and HALF = 11 rest on
the LFO trigger modes "Full Trigger" (fires on 15) and "Full & Half Trigger" (adds 11), the
FX managers' 11/15 test and the UI's three distinct values for 15 / 11 / 8. PARAM = 8
rests on the realtime hold/reset producers and the mute substitution. RELEASE = 0 rests on
`stopSound`, the MIDI-track note-off path, and the PlayerUnit release (task name
`stop_PUnit(int,bool)`, S-F049).

## 1.60 code map

| Address | What it is |
|---|---|
| `0x3546d8` | checkValidity (valid-type mask 0x9f01) |
| `0x350600` | StepData(type) constructor (125 direct callers) |
| `0x19bfc4` / `0x19bfbc` | Sequencer slot 80 `setStepSequenceDataTriggerType` / its step-editor thunk |
| `0x197174` | Sequencer slot 81, get step trigger type (workspace label) |
| `0x1901b8` | `Sequencer::setRealTimeSequenceData` |
| `0x190e64` | Sequencer slot 109 (pitch lock offset; `== 15` test) |
| `0x191218` | Sequencer processBlock (repeats typed 15 at `0x191554`; MIDI note-off at `0x191ca0`) |
| `0x19412c` | Sequencer processStep |
| `0x199ae0` | dispatcher (mute → 8 for the FX managers at `0x199d80` / `0x199efc`) |
| `0x1565f8` / `0x15f5cc` / `0x15edec` | PPM latch / apply / full voice start |
| `0x1637c8` / `0x1641a4` / `0x16392c` | PlayerUnit voice start `trigger_PUnit` / amp trigger `triggerAmp_PUnit(int,bool)` / release `stop_PUnit(int,bool)` (S-F049) |
| `0x13163c` (thunk `0x131634`) | LfoProcessor slot 2, receive trigger |
| `0x1263f4` | InsertFxParameterManager slot 2, receive trigger |
| `0x14bdf4` / `0x14c3f8` | MidiTrackOutputFormatter slot 2 / note processing (consumes +0x92 / +0x94) |
| `0x1c7a68` (thunk `0x1c7a60`) | TrackUnit slot 2 (type ignored) |
| `0x16b768` | `RealtimeTriggerHandler::triggerSoundInternal` (builds 15) |
| `0x16b030` | RealtimeTriggerHandler resetParameters (builds 8) |
| `0x16bf3c` / `0x16c294` | RealtimeTriggerHandler holdParameters (build 8 at `0x16c1a0` / `0x16c524`) |
| `0x16bbd4` | `RealtimeTriggerHandler::stopSound(int, bool)` (builds 0) |
| `0x3115c4` / `0x31166c` / `0x2fb874` | UI step colour / LED mask / edit index (15/11/8 distinct) |

## Quirks

- **Type 10 is a duplicate of 8** for playback (S-F043).
- **Type 12 makes no MIDI note** but still starts a retrigger whose repeats are FULL, and
  it becomes the track's note-off source (`+0xd90` copy; the note-off consequence is
  `guess`).
- **The step display does not distinguish 0, 9, 10 or 12**: the colour and LED helpers
  show them as an empty step, the edit index as FULL (S-F043). So a stored step of one of
  these types would not look like what it does (a consequence, not tested on a unit).
- **A release is accepted from realtime input only on MIDI tracks or when ITrack vt+0x38
  == 1** (S-F043; that vt+0x38 is a trigger-mode / gate setting is `guess`).
- **Mute changes the type only for the FX managers**; the player, LFO, TrackUnit and MIDI
  receivers get the unchanged type (E-F194).

## Validation evidence

- **Consumers** (S-F041): 71 instruction-text assertions, a flow-sensitive taint of the type
  value through every consumer, and whole-text scans; report sha256 `4352191d…886b`;
  critic re-run identical, with its own reading of every consumer.
- **Producers** (S-F042): all 125 constructor calls resolved; independent critic scans of
  vtable and thunk references, vt+0x140 calls, all 99 step-editor fetch sites, computed
  type writes (271 read-modify-write candidates, none a step type) and the file readers.
- **Behaviour** (S-F043), all real 1.60 code against the independent model, 0 mismatches:
  - E1, 2,800 cases: real dispatcher + real PPM / LFO / TrackUnit / MIDI formatter / FX
    manager slot 2, 7 types × track types 0–3, mute 0/1.
  - E2, 2,100 cases: real PPM apply + voice start with 17 PlayerUnit setters intercepted,
    7 types × `bRetriggerMode` 0/1.
  - E3, 1,400 cases: real processStep on a real Sequencer.
  - E4: real processBlock; types 12 and 15 dispatch [t, 15, 15, 15] with lock 11 = 4, the
    others dispatch once.
  - E5: real-code differential (10 vs 8: 0 differences in 400 + 300 cases).
  - Critic: seed 77, another 6,300 cases, 0 mismatches.
- **Refuted alternatives** (all disagree with the real code): 12 = FULL at the receivers
  (300/300), 10 = HALF (197/300; PPM 150/150), 0 = PARAM-only (100/100; PPM 300/300), LFO
  "Full & Half" fires on bit 2 (147/400), FX managers trigger on bit 4 (296/600), PPM 9 = 8
  (150/150), PPM 12 = 8 (300/300), only 15 starts a retrigger record (198/200).

## Relation to the effects pages

[docs/effects/ducker.md](../effects/ducker.md) and
[docs/effects/parameters.md](../effects/parameters.md) cite E-F194 for the event types.
S-F041–S-F043 confirm its FULL = 15, HALF = 11 and PARAM = 8 labels (still `likely`), its
checkValidity set and its mute rule. Two points change:

- E-F194's "**0 = no trigger**" is corrected: type 0 is a **release / note-off** (PPM
  release, MIDI note-off request, retrigger record cleared) (S-F043).
- E-F194's "9/10/12 no producer" holds and now also covers **11**: no 1.60 code builds
  HALF steps (S-F042).

## Unknowns

- The ViewDispatcher accessor (S-H034, deferred, `likely` unrelated).
- LFO use of +0x118 / +0x120 / +0x14c and the formatter's use of +0x92 / +0x94 (MIDI note
  output, S-H015) are static only.
- PPM time-stretch modes 1/2 (S-H033).
- processStep's record time on the playing path and the realtime dedupe (S-H013, S-H023).
- Whether any device ever stored types 9–12 in a project (`guess`).

## Model

[tools/seq/trigtypes.py](../../tools/seq/trigtypes.py): own code, no firmware bytes;
imports `struct`, `math`, [stepdata.py](../../tools/seq/stepdata.py) and
[paramlocks.py](../../tools/seq/paramlocks.py). `dispatch()` (dispatcher + receivers,
with mute), `ppm_apply()` (PPM apply → PlayerUnit setter calls), `process_step()`
(retrigger record and copies), the receiver triggers (`lfo_trigger`, `mtof_trigger`,
`ifpm_trigger`, `tu_trigger`, `ppm_latch`) and `effects(t, track_type, muted, lfo_mode,
lfo_on, retrig_mode)`, a one-call summary of what a type does. `NAMES` holds each type's
label and its status.
