# Step data and parameter locks (`prj::StepData`, ParamIndex 0–22)

Part of [Sequencer in firmware 1.60](README.md). Findings S-F032–S-F040 in the
[sequencer findings ledger](../../research-notes/S-sequencer/findings-ledger.md), with
E-F193/E-F194 and E-F095–E-F100 from the
[effects findings ledger](../../research-notes/F-effects/findings-ledger.md) for the
surroundings. Models: [tools/seq/stepdata.py](../../tools/seq/stepdata.py) (record, lock
words, accessors) and [tools/seq/paramlocks.py](../../tools/seq/paramlocks.py) (what each
lock does when a step plays).

**Scope: firmware 1.60 only.** Every address is a virtual address in `EP085_Main_R` 1.60,
12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`.
Addresses marked **[1.50]** belong to the 1.50 application. No firmware bytes, disassembly
or decompiled code are reproduced here. Read [DISCLAIMER.md](../../DISCLAIMER.md) first.

## Summary

A step is a **152-byte record**: a 12-byte header (track, step, trigger type) and **35
packed lock words**. Slots 0–22 hold the per-step parameter locks (ParamIndex), slots
23–28 and 29–34 hold the locks for FX unit 1 and FX unit 2 (S-F032). Each lock word packs
an 8-bit index, a signed 22-bit value and a 2-bit value-change type; an empty slot holds
the value −32768 (S-F033).

Five writer/reader families turn parameter values into lock words. Their value laws are
**bit-exact** against the real 1.60 code: 68,143 real calls, 0 mismatches (S-F033). The
whole StepData code is **unchanged from 1.50**: every 1.50 function re-locates
one-to-one with an identical body (S-F034).

In memory a pattern holds 16 separately allocated arrays of 64 records, one per track. In
the project file, the `Steps` blob is the same records written **track by track**:
offset (t·64 + s)·152. It is not step-major (S-F035).

What a lock slot **means depends on the track type** (S-F036). On sample tracks (type 0)
slots 0–9 and 13–15 are pitch, start, loop start, length, amp volume index, amp
attack/hold/release, LFO speed/depth, track volume, pan and send. Their value laws are
bit-exact at the receiver layer (S-F037). On MIDI tracks (type 2) the same slots carry note
numbers, velocity, pitch bend, aftertouch, note length and CC values (S-F038). Slots 10–12
(nudge, retrigger count and speed) are Sequencer-internal on every type. Slots 16–18 are
the high parts of 1–3 on sample tracks, and slots 19–22 drive nothing there (S-F039).

## Where it sits

```mermaid
flowchart TD
  M["Pattern step matrix<br/>PatternData+0x2c → 16 tracks × 64 records"] --> C["Sequencer collect 0x19386c<br/>(programmed steps only)"]
  C --> PS["Sequencer::processStep 0x19412c<br/>reads lock 10 (stepTime), 11/12 (retrigger)"]
  PS --> D["Dispatcher 0x199ae0<br/>gates by track type (ITrack vt+0x40)"]
  D -->|"type 0: slots 0–7"| PPM["PlayerParameterManager<br/>→ PlayerUnit setters"]
  D -->|"all types: slots 8, 9"| LFO["LfoProcessor"]
  D -->|"type ≠ 2: slots 13–15"| TU["TrackUnit volume / pan / send"]
  D -->|"type ≠ 2: FX slots 23–34"| FX["Insert FX managers (vt+0x18)"]
  D -->|"type 2: ordinals 0x80+k"| MF["MidiTrackOutputFormatter"]
  UI["Step editor / UI<br/>IStepSequenceEditor wrappers"] -->|"writers"| M
  F["Project file: Steps blob<br/>155,648 B per pattern"] <-->|"save 0x35dae0 / load 0x35606c"| M
```

The dispatcher and its receiver table are described in
[voice-triggering.md](voice-triggering.md) and, for the FX side, in
[docs/effects/ducker.md](../effects/ducker.md) (E-F193, E-F194). The trigger type in the
header (+8) has its own page: [trigger-types.md](trigger-types.md). Per-step nudge (lock
10) is on [nudge.md](nudge.md) and the retrigger locks 11/12 on
[step-timing-and-swing.md](step-timing-and-swing.md).

## The record (S-F032)

`sizeof(prj::StepData)` = **152 (0x98)**, shown four independent ways: the two real
constructors write exactly bytes 0…151; the step-matrix constructor strides 0x98; the
save writes 152·64 bytes per track; the newest file-version reader reads exactly 0x98
bytes (`kTotalBytes`).

| Offset | Size | Field | Empty / default |
|---|---|---|---|
| `+0` | int32 | track index | −127 (empty) or 0…15 |
| `+4` | int32 | step index | −126 (empty) or 0…63 |
| `+8` | int32 | trigger type ([trigger-types.md](trigger-types.md)) | 15 (default constructor); the typed constructor stores its argument verbatim |
| `+12 + 4·slot`, slot 0…34 | 35 × uint32 | lock words | `0x3f8000xx` with xx = the slot's index byte (below) |

Index bytes of an empty record: slots 0–22 carry idx 0–22, slots 23–28 carry 5–10 (FX
unit 1), slots 29–34 carry 5–10 again (FX unit 2).

- **isProgrammed** `0x351128` = track ≠ −127 **and** step ≠ −126. The type plays no part
  (1,134 emulated cases). `isEmpty` `0x35114c` is its inverse. Only programmed steps are
  collected for playback (E-F194).
- **checkValidity** `0x3546d8(sd, int& counter)`: a track outside {−127, 0…15} becomes
  −127; a step outside {−126, 0…63} becomes −126; a type that is not (≤ 15 unsigned with
  its bit set in mask **0x9f01**) becomes 15. Each bad field adds 1 to the counter; the
  function logs once when the counter was 0 (4,536 emulated cases). **Valid types = {0,
  8, 9, 10, 11, 12, 15}.**

## Lock-word packing (S-F033)

| Bits | Field |
|---|---|
| 0–7 | idx (the parameter index; for MIDI-track ordinals 0x80 + k, the full byte) |
| 8–29 | value22, **signed** |
| 30–31 | vct (value-change type, the `ValueChangeTypeToNextStepData` argument; writers store `r3 & 3`) |

Empty value22 = **−32768**, so an empty word is `0x3f800000 | idx`. (An earlier reading
of this pattern as float 1.0 was wrong; the earlier 1.50 description R001 **[1.50]** of the
packing holds.)

## The five writer/reader families (S-F033)

All five are bit-exact against the real 1.60 code (68,143 calls, and the same calls
through the 1.50 code give identical results). F() below is float32 rounding.

### 1. OnlyIndex — raw integer (writer `0x351814`, reader `0x3533bc`)

Used for every integer lock (ParamIndex 0–4 and 9–22, and all MIDI ordinals 0x80+k).

- idx **5–8**: the writer does nothing; the reader returns −32768.
- idx **1–3** (start, loop start, length on sample tracks): the value is split at
  1,411,200 (= 32 s at 44.1 kHz):

```math
q = \operatorname{trunc}(v / 1411200),\qquad r = v - 1411200\,q
```

  q goes into the **companion slot 16 / 17 / 18** (from a 3-entry table at `0x8ab188`;
  q = 0 stores −32768), r into the own slot. The reader returns
  r + 1,411,200 · companion, unless the companion is −32768.
- **every other idx**: slot = **idx & 0x7f**, value stored as `v & 0x3fffff`. There is no
  bounds check on the slot and no clamp on the value: −2,097,152…2,097,151 round-trip,
  larger values wrap (S-F021). Writing −32768 reads back as empty.

A MIDI ordinal 0x80 + k is "every other idx": it lands in slot k with no companion split
and no 5–8 exclusion (S-F036).

The firmware method names are `setStepSequenceDataIndividuallyOnlyIndex` and its reader.
Earlier workspace notes called this pair "setAsIndex / getAsIndex"; the facts tested on
those addresses stand, only the name was corrected.

### 2. AsFloat — normalised value (writer `0x3518d4`, reader `0x353424`), idx 5–8 only

```math
p = \mathrm{F}(v \cdot 2097151.0),\qquad r = \operatorname{rne}(p)
```

rne = round half to even (done by adding 1.5·2⁵² in double and taking the low word).

- trunc(v) = −32768 → the slot is set empty.
- −2²² ≤ r < 2²² → stored = the low 22 bits of r, sign-extended. Values outside ±1
  therefore **wrap**, they are not saturated: 1.5 → −1,048,578, 2.0 → −2, −2.0 → +2.
- r < −2²² → 0; r ≥ 2²² → −1. ±inf and most NaNs store 0; NaNs with low payload bits
  (0x7fc00001, 0x7f800001) store −1.
- Reader: value = F(F(trunc(field)) × K), K = the float32 with bit pattern `0x35000004`
  (≈ 1/2097151). An empty field reads −32768.0.

Refuted alternatives (on 1,612 in-range real results): a saturating clamp (the plain
"round(v·2097151)" reading, 474 disagreements), truncation (530), a double-precision
product (200).

### 3. AsIndex — integer index in a range (writer `0x351964`, reader `0x353480`), idx 5–8 only

The writer takes an index i and a bool b; a juce::Range (lo, hi) (hi exclusive) chosen by
idx and b converts it to a normalised value, then the AsFloat tail stores it:

```math
v = \mathrm{F}(i - lo) \,/\, \mathrm{F}(hi - 1 - lo),\qquad i' = \operatorname{round}\big(lo + \mathrm{F}(\mathrm{F}(\mathit{field}/2097151)\cdot(hi-1-lo))\big)
```

| idx | writer range | reader range |
|---|---|---|
| 5, 6, 7 | (0, 128) for both b | (0, 128) for both b (the two range functions are swapped between writer and reader, but they are equal) |
| 8 | b = 1 → (0, 12); b = 0 → (0, 128) | **always (0, 12)** |

So an AsIndex write of idx 8 with b = 0 and i = 0 / 64 / 127 reads back as 0 / 6 / 11.
S-F040 shows the step editor never does that (see [Quirks](#quirks-and-edge-cases)).

### 4–5. FX AsFloat / FX AsIndex (writers `0x351b94` / `0x351c70`, readers `0x35357c` / `0x3535dc`)

The FX lock for FX unit u (0 or 1) and FxParamIndex f goes to

```math
\mathit{slot} = 23 + 6u + T[f]
```

T is a 72-entry signed table (`0x8ab198`, read by the lookup `0x351b5c`; f > 71 gives
−1). The unit is not checked. FxAsIndex (switch `0x351c90`) writes only the **49 cases
with a range** (f = 0–10, 23–34, 41–45, 50–54, 56–71) and returns without writing for the
others; the reader (switch `0x353618`) returns the raw field for cases without a range.
Two ranges noted in the code: FX 0 is (0, 10) / (1, 101) by b, the same in writer and
reader; **FX 5** maps b = 1 → (0, 7) in the writer but b = 1 → (1, 101) in the reader.

T, as a mapping f → sub-slot (identical in 1.50, S-F034):

| f | 0–4 | 5–40 | 41–45 | 46–49 | 50–55 | **56** | 57–60 | 61–66 | 67–71 |
|---|---|---|---|---|---|---|---|---|---|
| sub-slot | 0,1,2,3,5 | 0–5, six times | 0,1,2,3,5 | 0,1,2,5 | 0–5 | **−1** | 0,1,2,5 | 0–5 | 2,3,0,1,5 |

**T[56] = −1** is the only negative entry. An FxParamIndex 56 lock therefore lands in slot
22 + 6u: for unit 0 that is **ParamIndex slot 22** (its idx byte is overwritten with 56);
for unit 1 it is slot 28, sub-slot 5 of unit 1's range. The earlier 1.50 description
R002 **[1.50]** ("0–71 → 0–5") is wrong for f = 56, in 1.50 too. Whether f = 56 is ever
written is `guess` (open item S-H008 in the research workspace). Which effect parameter each
FxParamIndex row is: [docs/effects/parameters.md](../effects/parameters.md) (E-F159).

## Step matrix in memory and in the file (S-F035)

**In memory.** PatternData+0x24 is the step-matrix object (constructor `0x353bc4`, whose
only caller is `0x35de70`, the SceneData content initialiser (S-F044)):

| Offset (from the matrix object) | Contents |
|---|---|
| `+0` | number of tracks, 16 |
| `+1` | max steps, 64 (also the per-track array size) |
| `+2` | lower limit, 4 |
| `+3` | 16 |
| `+4` | pattern length (the "length object" of S-F016 is this object) |
| `+8` (= PatternData+0x2c) | → 16 track pointers, each to its own allocated array of 64 records |

Record address = **tracks[t] + 152·s**. Read at collect `0x193a64–0x193a70`, the
trigger-type setter `0x19c198–0x19c1a8`, slot 77 `0x19c5a4–0x19c5b0`, the FX reader
`0x196e20–0x196e3c` and the builders at `0x19d2fc` / `0x19bcdc`; confirmed in emulation
(2,048 setter calls, 4,096 FX reads).

**In the project file.** The serialised `Steps` blob (inside a zlib stream, see
[docs/project-format.md](../project-format.md)) is **155,648 B = 16 × 64 × 152** raw
records, **track-major**:

```math
\mathit{offset}(t, s) = (t \cdot 64 + s)\cdot 152,\qquad \text{lock } k \text{ at } \mathit{offset} + 12 + 4k
```

The save `0x35dae0` writes 152·64 bytes per track in track order (loop `0x35db24–0x35db5c`);
the load `0x35606c` reads in the same order. Both are identical in 1.50. A real
device-written project confirms it: 2,780 programmed records fit only track-major, 0 fit
only step-major (40 fit both because s = t). The one record that fit neither was a
synthetic test edit made earlier under the step-major assumption. **A step-major reading
(step·2432 + track·152) is wrong**, and any per-step labels produced with a step-major
decoder have step and track swapped.

**File versions.** The load uses one reader per project version: the newest reads 152 B
(the record, header included, `0x354f7c`); two older readers read 0xb8 (`0x35518c`) and
0x70 (`0x355324`) bytes. The sizes are `confirmed`; how the older records map to slots was
not examined (S-H030, deferred).

**Header vs position.** No code enforces header (+0, +4) = matrix position: readers and
writers address records by (t, s) arguments, and copy and load copy the header verbatim.
They are equal in practice (`likely`): the realtime recording path stores the record at
(header track, quantised step) after writing that step into the header, and all 2,820
unedited programmed records of the real project agree. The UI step-entry path was not
traced (S-H031). If they ever differed, stepTime would use the header step (S-F012).

## What each slot means (S-F036–S-F039)

The dispatcher `0x199ae0` reads the locks and sends them to the track's receivers, gated by
the **track type** (ITrack vt+0x40) (S-F036):

- type 0 → PlayerParameterManager (PPM): integer block 0–4, float block 5/6/7, then its
  trigger;
- every type → LfoProcessor: 8 (float) and 9 (integer), then the LFO trigger;
- type ≠ 2 → FX managers, TrackUnit trigger, then 13/14/15;
- type 2 (MIDI) → MidiTrackOutputFormatter: 0x85, 0x87, 0x8d–0x96, 0x80–0x84, then its
  trigger.

Types 1 and 3 behave as "≠ 2, ≠ 0": slots 8/9 and 13–15, no PPM. Their names are not
established ("thru" is `guess`).

### ParamIndex 0–22 per track type

Sample = track type 0. "Types 1/3" = the other non-MIDI types. MIDI = type 2, ordinal
0x80 + slot. "—" = not read at playback on that type. Labels: everything here is
`confirmed` (S-F036–S-F039) unless marked.

| Slot | Sample track (type 0) | Types 1/3 | MIDI track (type 2) | Family |
|---|---|---|---|---|
| 0 | **pitch**, cents | — | 0x80 **note 1** (+ transpose) | OnlyIndex |
| 1 | **sample start**, samples | — | 0x81 **note 2** | OnlyIndex (split → 16 on non-MIDI ordinals) |
| 2 | **loop start**, samples | — | 0x82 **note 3** | OnlyIndex (split → 17) |
| 3 | **length**, samples | — | 0x83 **note 4** | OnlyIndex (split → 18) |
| 4 | **amp volume index** (always sent; "velocity" is `guess`) | — | 0x84 **velocity** | OnlyIndex |
| 5 | **amp attack**, normalised 0…1 | — | 0x85 **pitch bend** | AsFloat / AsIndex; MIDI: OnlyIndex |
| 6 | **amp hold**, normalised | — | 0x86 **note length** (read by the Sequencer, law not emulated) | AsFloat / AsIndex; MIDI: OnlyIndex |
| 7 | **amp release**, normalised | — | 0x87 **aftertouch** | AsFloat / AsIndex; MIDI: OnlyIndex |
| 8 | **LFO speed**, normalised | same | same (formatter ignores 0x88) | AsFloat |
| 9 | **LFO depth** | same | same (ignores 0x89) | OnlyIndex |
| 10 | **nudge**, 1/192 QN (Sequencer, [nudge.md](nudge.md)) | same | same (ignores 0x8a) | OnlyIndex |
| 11 | **retrigger count** (Sequencer) | same | same (ignores 0x8b) | OnlyIndex |
| 12 | **retrigger speed** (Sequencer) | same | same (ignores 0x8c) | OnlyIndex |
| 13 | **track volume** (fader) | same | 0x8d **CC1 param 3** value | OnlyIndex |
| 14 | **track pan** | same | 0x8e **CC1 param 4** | OnlyIndex |
| 15 | **send level** | same | 0x8f **CC1 param 5** | OnlyIndex |
| 16 | companion (high part) of 1 | — | 0x90 **CC1 param 6** | OnlyIndex |
| 17 | companion of 2 | — | 0x91 **CC2 param 1** | OnlyIndex |
| 18 | companion of 3 | — | 0x92 **CC2 param 2** | OnlyIndex |
| 19 | no parameter | no parameter | 0x93 **CC2 param 3** | OnlyIndex |
| 20 | no parameter | no parameter | 0x94 **CC2 param 4** | OnlyIndex |
| 21 | no parameter | no parameter | 0x95 **CC2 param 5** | OnlyIndex |
| 22 | no parameter (FxParamIndex 56, unit 0, also lands here) | no parameter | 0x96 **CC2 param 6** | OnlyIndex |
| 23–28 | FX unit 1, sub-slots 0–5 | same | not dispatched (MIDI tracks skip the FX managers) | FX AsFloat / AsIndex |
| 29–34 | FX unit 2, sub-slots 0–5 | same | not dispatched | FX AsFloat / AsIndex |

Notes on the table:

- On MIDI tracks the 0x80+k ordinals bypass the companion split, so slots 16–18 carry CC
  values there, not high parts.
- The MIDI CC names come from the firmware property names (`MidiCc1Data param3..6Value` /
  `param3..6CcNo`, `MidiCc2Data param1..6Value` / `param1..6CcNo`); the critic raised them
  from `likely` to `confirmed` (S-F038).
- The only *playback* reader of 13/14/15 is the dispatcher. The mixer and step-edit UI
  also read and write them through the step-editor interface (for example
  `MixerViewController::didChangeEncoderValue` `0x26b8d4` → `0x2f3d94`) (S-F036).

### Sample-track value laws (S-F037)

Bit-exact at the receiver layer: the real dispatcher feeding the real receivers, and the
real PPM apply `0x15f5cc` (+ voice start `0x15edec`) feeding 17 intercepted PlayerUnit
setters. "Empty" means the slot holds −32768.

| Slot | Receiver path | Value law | When empty |
|---|---|---|---|
| 0 pitch | PPM +0x48 → on a voice start (types 15, 12) PlayerUnit `0x1648c4` (+0x170); on types 8–11 the pitch change `0x1648d4` | `0x1648d4` clamps to ±2400 cents (±1200 in mode 2) | PlaybackData `pitchCent` +0x34 (voice start only) |
| 1 start | PPM +0x30 → `0x16556c` | stored min(v, sample length PPM+0x74); the player gets max(v, 0) | `startSample` +0x24 |
| 2 loop start | PPM +0x40 → `0x1658e0` | stored min(v, +0x74); loop = start if end < 128, else min(v, end − 128) | `loopStartSample` +0x28 |
| 3 length | PPM +0x38 → `0x1656a0` | stored min(v, +0x74); end = min(start + length, +0x74) | `lengthSample` +0x2c |
| 4 amp volume index | PPM +0x68 → `0x1642a4` (+0x19c) | **sent and flagged even when empty**; the value is used iff ≠ −32768 | AmpEnvelopeData `volumeIndex` +0x40 |
| 5 / 6 / 7 attack / hold / release | PPM +0x50 / +0x58 / +0x60 → `PlayerUnit::setAttackIndex_proc` `0x163a84` / `setHoldIndex_proc` `0x163ce4` / `setReleaseIndex_proc` `0x163f44` | AsFloat value passed verbatim (float32) | float32 of `attackNorm` / `holdNorm` / `releaseNorm` on a voice start (15, 12), or on types 9/11 when `bRetriggerMode` (+0x46) is set |
| 8 LFO speed | LFO slot 5 → +0xf0 | normalised value (all track types) | no receiver call |
| 9 LFO depth | LFO slot 4 → +0xf4 | raw integer (all track types) | no receiver call |
| 13 volume | TrackUnit struct +0x120 | alt = clamp(v, 0, 127), useAlt = 1 | no receiver call |
| 14 pan | TrackUnit struct +0x11c | alt = clamp(v, −64, 64), useAlt = 1 | no receiver call |
| 15 send | TrackUnit struct +0x124 | alt = clamp(v, 0, 127), useAlt = 1 | no receiver call |

- **Empty slots**: no receiver call for any index **except 4**.
- The PPM trigger only latches (+0x2c0 / +0x2c4 / +0x2c8, PlayerUnit +0x149); the
  PlayerUnit render `0x167c00` applies the latch through `0x15f5cc`
  ([voice-triggering.md](voice-triggering.md), S-F049).
- The TrackUnit clamp bounds come from the real struct constructor `0x1c3b70`; the
  volume / pan / send stages are the effects-side E-F095, E-F097, E-F099 and E-F100
  ([docs/effects/signal-flow.md](../effects/signal-flow.md)).
- The LFO lock block downstream (lock block → active block → speed remap `0x134fc4`) is
  `likely`, not emulated (S-H032).
- Domain: PPM+0x7c = 0. The time-stretch modes 1/2 were not tested (S-H033).

### MIDI-track value laws (S-F038)

At the formatter (`MidiTrackOutputFormatter` slot 4 `0x14be70`), bit-exact including the
real default loader `0x14d9a4`:

| Ordinal (slot) | Target | Law / default |
|---|---|---|
| 0x80 (0) note 1 | +0xa4 | v + SequencerData `transpose` +0x34 |
| 0x81–0x83 (1–3) notes 2–4 | +0xa8 / +0xac / +0xb0 | raw |
| 0x84 (4) velocity | +0xb4 | low byte |
| 0x85 (5) pitch bend | +0xe8 | INT_MAX unless gate +0x1bc; default MidiCc1Data `pitchBendValue` +0x24 |
| 0x86 (6) note length | read by Sequencer processBlock `0x191bd4` into the note-off record (converter `0x34e1f8`) and by slot 68 `0x1923e0` | law not emulated (S-H015) |
| 0x87 (7) aftertouch | +0xec | INT_MAX unless gate +0x1c0; default MidiCc1Data `afterTouchValue` +0x28 |
| 0x8d–0x90 (13–16) | +0xf0…+0xfc (gates +0x1c4…) | MidiCc1Data param 3–6; CC numbers from `param3..6CcNo` +0x3c…+0x48 |
| 0x91–0x96 (17–22) | +0x100…+0x114 | MidiCc2Data param 1–6; CC numbers from `param1..6CcNo` +0x3c…+0x50 |

The formatter's jump table sends cases 6 and 8–12 to its exit, so 0x88–0x8c do nothing
there; slots 8–12 keep their all-track meaning.

### Slots 16–22 on sample tracks (S-F039)

16/17/18 are the companions of 1/2/3. 19–22 drive no parameter on types ≠ 2: a
differential probe on the real dispatcher changed receiver bytes in **0 of 456** cases on
types 0/1/3 with locks in 19–22, and in **144 of 144** on type 2.

Their only reader on sample tracks is Sequencer slot 104 `0x19ee90` (step-editor
interface entry 33). It tests every slot for presence (types ≠ 2: slots 1–3, 5–7, 13–22;
type 2: all but 4 and 8–12, with slot 0 range-checked 36…84) and returns 1 if any
programmed step has such a lock, 0 when its two track-type arguments are equal or 0↔1.
Code `confirmed`; its role, "changing the track type would drop these locks", is `likely`.

## Data and object layout

| Object | Offset | Contents |
|---|---|---|
| `prj::StepData` (152 B) | `+0` / `+4` / `+8` | track / step / trigger type |
| | `+12 + 4k` | lock word k (k = 0…34) |
| Step matrix (PatternData+0x24) | `+0`…`+4`, `+8` | see [the table above](#step-matrix-in-memory-and-in-the-file-s-f035) |
| PlayerParameterManager (0x2d8 B, vt `0x84970c`) | `+0x30`, `+0x38`, `+0x40`, `+0x48` | locked start, length, loop start, pitch |
| | `+0x50` / `+0x58` / `+0x60`, `+0x68` | locked attack / hold / release, volume index |
| | `+0x74`, `+0x7c` | sample length, time-stretch mode |
| | `+0x2c0` / `+0x2c4` / `+0x2c8` | latched offset / type / double |
| LfoProcessor | `+0xf0` / `+0xf4` | lock block words 0 / 1 (speed / depth) |
| TrackUnit structs | `+0x11c` / `+0x120` / `+0x124` | pan / volume / send lock structs |
| MidiTrackOutputFormatter (0x450 B, vt `0x848674`) | `+0xa4`…`+0xb4`, `+0xe8`, `+0xec`, `+0xf0`…`+0x114` | notes 1–4, velocity, pitch bend, aftertouch, CC values |

Receiver table entries (Sequencer+0x1d0, E-F193), as stored by constructTrack
(`0x1bbcc8–0x1bbce8` / `0x1bb21c`): +0x44[t] = +0x84[t] = PPM; +0x144[t] =
LfoProcessor+0x90; +0x184[t] = TrackUnit+0xa0; +0x1c4/+0x204/+0x244[t] = one
MidiTrackOutputFormatter.

## 1.60 code map

| Address | What it is |
|---|---|
| `0x350010` / `0x350600` | `StepData()` / `StepData(type)` constructors |
| `0x350960` / `0x350e28` | copy constructor / operator= (copy all 152 bytes, header included) |
| `0x351128` / `0x35114c` / `0x351174` | isProgrammed / isEmpty / isSameTrigger |
| `0x3546d8` | checkValidity (type mask 0x9f01) |
| `0x351814` / `0x3533bc` | OnlyIndex writer / reader (raw integer, companion split for 1–3) |
| `0x3518d4` / `0x353424` | AsFloat writer / reader (idx 5–8) |
| `0x351964` / `0x353480` | AsIndex writer / reader (idx 5–8) |
| `0x351b94` / `0x35357c` | FX AsFloat writer / reader |
| `0x351c70` (switch `0x351c90`) / `0x3535dc` (switch `0x353618`) | FX AsIndex writer / reader |
| `0x351b5c` / `0x351b78` | T lookup / companion lookup |
| `0x8ab188` / `0x8ab198` | companion table (16, 17, 18) / FX sub-slot table T (72 entries) |
| `0x351538`, `0x3503e8`, `0x350544` | copy-with-flags and two lock assign helpers (roles beyond code shape not established) |
| `0x353bc4` | step-matrix constructor (single caller: PatternData constructor `0x35de70`) |
| `0x35428c` / `0x3547cc` | setLength / matrix validator |
| `0x35dae0` / `0x35606c` | `Steps` save / load |
| `0x354f7c` / `0x35518c` / `0x355324` | record readers per project version: 152 B / 0xb8 / 0x70 |
| `0x19bfc4` | Sequencer slot 80, `setStepSequenceDataTriggerType` (the only matrix store of a type) |
| `0x19c560` / `0x19bb7c` | Sequencer slot 77 isStepProgrammed / slot 73 set step |
| `0x196dd0` / `0x19d0b4` | Sequencer FX lock reader / FxAsIndex builder |
| `0x19cbac` / `0x196f50` | Sequencer slot 84 (AsIndex wrapper, step-editor entry 13) / slot 89 (getAsIndex wrapper, entry 18) |
| `0x1970c0` / `0x19700c` | Sequencer slots 87 / 88 (step-editor entries 16 / 17) |
| `0x19ee90` | Sequencer slot 104 (entry 33): any type-specific lock present |
| `0x190e64` | Sequencer slot 109: pitch lock = old lock + delta, clamped ±2400 (±1200 in mode 2) |
| `0x199ae0` | dispatcher (locks + trigger to the track's receivers) |
| `0x15bea0`; `0x1565f8` / `0x156f48` / `0x156624` | PPM constructor; slots 3 (latch trigger) / 4 (integer locks 0–4) / 5 (float locks 5–7) |
| `0x15f5cc` / `0x15edec` | PPM apply latched trigger / full voice start |
| `0x1648c4` / `0x1648d4` | PlayerUnit pitch at voice start / pitch change |
| `0x16556c` / `0x1658e0` / `0x1656a0` | PlayerUnit start / loop / end |
| `0x1642a4` | PlayerUnit volume index (+0x19c) (workspace label) |
| `0x163a84` / `0x163ce4` / `0x163f44` | `PlayerUnit::setAttackIndex_proc` / `setHoldIndex_proc` / `setReleaseIndex_proc` |
| `0x131634` / `0x131730` / `0x131758` | LfoProcessor slots 2 (trigger) / 4 (depth, idx 9) / 5 (speed, idx 8) |
| `0x1c7a60` / `0x1c8320` → `0x1c8328` | TrackUnit slot 2 (trigger, clears useAlt) / slot 4 (locks 13/14/15) |
| `0x1c3b70` | TrackUnit lock struct constructor (clamp bounds) |
| `0x14d25c`; `0x14bdf4` / `0x14be70` | MidiTrackOutputFormatter constructor; slot 2 (trigger) / slot 4 (locks 0x80–0x96) |
| `0x14d9a4` / `0x14d788` | formatter CC defaults loader / default-note loader |
| `0x309cfc` / `0x30a264` | `ModelInterface::getLfoSpeed` / the setLfoSpeed lock write (idx 8, AsFloat) |
| `0x34ccb0` / `0x34cd70` | range functions (0, 128) / (0, 12) |

**1.50 → 1.60 re-location (S-F034).** Matched by masked code shape (unique over 24,498
1.60 and 24,511 1.50 function starts), not by address offset; bodies identical apart from
call targets, pool and jump-table address words and code-address halves:

| [1.50] | 1.60 |
|---|---|
| OnlyIndex 0x34ef94 | 0x351814 |
| AsFloat 0x34f054 | 0x3518d4 |
| AsIndex 0x34f0e4 | 0x351964 |
| FX AsFloat 0x34f314 | 0x351b94 |
| FX AsIndex 0x34f3f0 (switch 0x34f410) | 0x351c70 (switch 0x351c90) |
| FX reader switch 0x350d98 | 0x3535dc (switch 0x353618) |
| validator 0x351e58 | 0x3546d8 |
| isProgrammed 0x34e8a8 | 0x351128 |
| initialisers 0x34dd80 / 0x34d790 | 0x350600 / 0x350010 |
| tables 0x8a8f90 / 0x8a8fa0 | 0x8ab188 / 0x8ab198 (contents equal) |
| trigger-type setter 0x190500 (Sequencer vtable slot 80) | 0x19bfc4 (slot 80); only change: ThreadBox offset +0x18a0 → +0x1850 |

22 more cluster functions (readers, copy constructor, operator=, matrix constructor,
setLength, save/load, the three version readers, the matrix validator) are identical. No
1.50 anchor lacks a 1.60 counterpart.

## Quirks and edge cases

- **Wrap, not clamp.** AsFloat values outside ±1 wrap around the 22-bit field
  (1.5 → −1,048,578). OnlyIndex values outside ±2²¹ wrap too (S-F033, S-F021).
- **No bounds checks.** OnlyIndex uses idx & 0x7f and the FX writers do not check the
  unit, so out-of-range arguments write past the 152-byte record (code `confirmed`;
  reachability unknown).
- **idx 8 range mismatch (S-F040).** The AsIndex writer has two ranges for idx 8 but the
  reader only one. The step editor never hits it: the AsIndex writer's callers are
  setRealTimeSequenceData `0x1901b8` (all four sites pass idx 6) and the slot-84 wrapper;
  no constant-idx-8 call reaches the AsIndex wrapper or the getAsIndex wrapper. The only
  constant-8 lock accesses are AsFloat (setLfoSpeed / getLfoSpeed). So idx 8 is stored as
  a normalised float, and `getLfoSpeed` `0x309cfc` turns it into an index with (0, 128)
  when LFO sync is off and (0, 12) when it is on: the meaning follows the **current**
  sync setting. A free index i read while synced therefore shows round(i/127·11)
  (`likely`); unreachability from variable-idx callers is `likely`.
- **FX 5 range mismatch** (writer b = 1 → (0, 7), reader b = 1 → (1, 101)): code
  `confirmed`; whether it is reachable or a bug is `guess` (S-H008).
- **FxParamIndex 56 overwrites ParamIndex slot 22** for unit 0 (T[56] = −1). On a MIDI
  track such a lock would read as CC2 param 6 (`guess` reachability).
- **Lock 4 is always sent**, even when empty; the PPM then falls back to the envelope's
  volume index (S-F037).
- **NaN locks** store 0 or −1 depending on payload (S-F033); that a lock value can be NaN at
  all is `guess`.
- **Header = position is not enforced** (S-F035); only practice keeps them equal.

## Validation evidence

- **Record and header** (S-F032): 71 checks pass, report sha256 `ded42c74…4fd`; critic re-run
  identical plus an independent emulator rig. isProgrammed 1,134 cases, checkValidity
  4,536 cases, typed constructor 22 type values.
- **Packing and value laws** (S-F033): **68,143 real 1.60 calls** across the ten writer/reader
  entry points, 0 mismatches against the model; the same calls through the 1.50 code
  identical. Inputs include edge integers (0, ±1, ±2²¹, ±2²², INT_MIN/MAX, −32768,
  1,411,200·k ± 1), float edges (±0, ±1, 1.5, ±2, 3e38, ±inf, five NaN payloads, a
  denormal), out-of-range idx 35…255, fxIdx 72…255 and units 2 / −1. Three alternatives
  refuted (above).
- **Re-location** (S-F034): 33 code rows unique by masked shape; critic raw word diff of 17
  pairs.
- **Matrix** (S-F035): five static sites; emulated setter (2,048 calls) and FX reader (4,096
  reads); a real device-written project (2,780 track-major-only records, 0
  step-major-only).
- **Meanings** (S-F036): 73 instruction assertions + 3,000 real-dispatcher cases, report
  sha256 `e06f5ca4…5445`; critic seed 77, 4,000 + 4,000 cases, 0 mismatches, and own
  scans (no ARM `blx #imm`, no other inline value22 decode, no constant 16–22 / 0x85 /
  0x87 / 0x8d–0x96 at indirect accessor calls).
- **Sample-track laws** (S-F037): E1 3,000 dispatcher → receiver cases, E2 3,000 PPM apply →
  PlayerUnit cases, 0 mismatches; critic 8,000 more. Refuted alternatives: 13 = pan / 14 =
  volume (1,169 / 3,000 disagree), idx 1/2/3 unclamped (559), MIDI 0x81–0x83 with the
  companion split (735), idx 4 skipped when empty (485), HALF/PARAM pitch to the full
  pitch setter (672).
- **MIDI laws** (S-F038): in the same E1 run, including the real default loader.
- **Slots 19–22** (S-F039): differential probe, 0/456 vs 144/144.
- **idx 8** (S-F040): static, worker + critic.

## Relation to the project-format page

[docs/project-format.md](../project-format.md) describes the same record from a real 1.50
project file and the 1.50 writers. This page is based on the 1.60 code, run in emulation,
plus a check against a real project file. The StepData code is identical in 1.50 and 1.60
(S-F034), so the two pages describe the same format.

**Where they agree:** the 152-byte record = 12 + 35 × 4; the zlib-compressed `Steps` blob
of 155,648 B with all 64 step slots present whatever the pattern length; empty header
values −127 / −126; the packed word `[vct:2 | value22 signed | idx:8]` with the −32768
empty value (`0x3f800000 | idx`); slots 0–22 / 23–28 / 29–34; the FX slot law
23 + 6·unit + T[f]; idx 5–7 as normalised values with an (0, 128) index range; integer
storage for the other indices; the 1,411,200 split of 1–3 into companions 16/17/18. The
project page's example (slot-6 locks equal to 8/127…11/127, packed fields 8…11 × 16513)
agrees with the AsIndex law: 2,097,151 = 127 × 16,513, so i/127 stores exactly i × 16,513.

**Where they disagreed** (this page is better evidenced in each case). As of December 2026 project-format.md has been
corrected on all seven points below, with "Corrected 2026-12" notes; the list is kept as the record of what changed:

1. **Blob order.** project-format.md gives step-major order, "step·16·152 + track·152" /
   `step*2432 + track*152`. The 1.60 and 1.50 save/load code writes **track-major,
   (t·64 + s)·152**, and in a real project 2,780 records fit only track-major, 0 only
   step-major (S-F035).
2. **Header fields.** project-format.md calls +0 "trigger / first value", +4 "second
   value" and +8 "constant 15 — flags/param-count (inferred)". They are the **track index**,
   the **step index** and the **trigger type** (default 15; valid {0, 8, 9, 10, 11, 12, 15})
   (S-F032; also E-F194).
3. **Parameter names.** project-format.md says the ParamIndex names are "not recoverable
   from the binary alone". They were recovered by following each lock to its consumer,
   and they depend on the track type (S-F036–S-F039, table above). Its *likely* "1–3 = start /
   loop start / length in samples" and *guess* "16–18 are overflow slots" are now
   `confirmed` for sample tracks.
4. **"23 main lockable params".** On sample tracks 13 of the 23 slots drive a receiver
   parameter at playback (0–9, 13–15) and 3 are Sequencer-internal (10–12); 16–18 are
   companions and 19–22 drive nothing (S-F039). On MIDI tracks the same slots have other
   meanings (S-F038).
5. **Value law.** "value = round(v × 2097151)" is refined: the product is rounded to
   float32, then rounded half to even, and values outside ±1 **wrap** (S-F033).
6. **idx 8.** "0–127, or a 12-step range when the AsIndex flag is set" describes the writer
   only; the AsIndex reader always uses (0, 12), and in 1.60 the UI stores idx 8 as a float
   whose index meaning follows the LFO sync setting (S-F033, S-F040).
7. **FX table.** "maps it through a 72-entry table to a sub-slot 0–5" is wrong for f = 56
   (T[56] = −1, slot 22 + 6·unit) (S-F034).

One item is still not reconciled (project-format.md carries an open note): it says the record reader accepts
"kVersionNo 1 and 2". The 1.60 load has **three** per-version record readers (152, 0xb8
and 0x70 bytes); which version number selects which reader was not examined (S-H030).

## Unknowns

- How the two older file-version readers map their records to slots (S-H030).
- Header = position on the UI step-entry path (S-H031).
- The LFO lock block downstream (S-H032) and the PPM time-stretch modes 1/2 (S-H033).
- The MIDI note-length (0x86) law (S-H015).
- When locks are applied and reverted around a trigger (S-H012, in progress).
- Reachability of the FX 5 range mismatch, FxParamIndex 56 and out-of-range writes (S-H008).
- Names of track types 1 and 3; whether lock 4 is velocity.
- `guess`, not tested: the realtime trigger `0x16b768` writes idx 0–4 and 0x80–0x84 (pad
  velocity → idx 4 / 0x84?); setRealTimeSequenceData writes idx 6 (hold) and 0x86
  (length) from the hold duration; `0x16b030` writes 13/14/15/0x85.

## Model

- [tools/seq/stepdata.py](../../tools/seq/stepdata.py): own code, no firmware bytes,
  `struct`/`math` only. The record (`ctor`, `header`, `is_programmed`, `check_validity`),
  word packing (`pack`, `unpack`), all five families (`only_index` / `get_index`,
  `as_float` / `get_float`, `as_index` / `get_as_index`, `fx_as_float` / `fx_get_float`,
  `fx_as_index` / `fx_get_index`) and `matrix_record_offset` for the track-major blob.
  Table data (the companion slots, T, and the juce::Range of each case) are parameters:
  take them from this page (companions 16/17/18, the T mapping, the range tables) or from
  your own copy of the 1.60 application.
- [tools/seq/paramlocks.py](../../tools/seq/paramlocks.py): `dispatch()` (the dispatcher
  and the receivers it calls) and `ppm_apply()` (PPM apply → PlayerUnit setters), on byte
  buffers you initialise; the `MEANING` table lists every slot. Imports `stepdata.py`.
