# Voice triggering: from a dispatched step to sound

Part of [Sequencer in firmware 1.60](README.md). Findings S-F049–S-F051, with S-F043 and S-F047
for the surroundings, in the
[findings ledger](../../research-notes/S-sequencer/findings-ledger.md). Effects findings
E-F193–E-F201 are in the
[effects findings ledger](../../research-notes/F-effects/findings-ledger.md) (as F193–F201
there). Model: [tools/seq/voice_trigger.py](../../tools/seq/voice_trigger.py). The
in-progress lock work uses [tools/seq/lock_persist.py](../../tools/seq/lock_persist.py).

Scope: `EP085_Main_R` 1.60, 12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`.
Every address below is for this file only. See [DISCLAIMER.md](../../DISCLAIMER.md).

## Summary

This page follows a step from the moment the sequencer dispatches it at sample offset
*o* of a 64-sample block to the moment the sample track plays it. All three findings are
**confirmed** in the domain stated below: bit-exact against the real 1.60 player code in
emulation, including the real sample read path. A first comparison with recordings from
one SP-16 (2026-12-16) confirms the 44-sample hand-over; see
[Checked on a unit](#checked-on-a-unit-2026-12-16).

- **One voice per track.** Each sample track has one PlayerUnit with one time-stretch
  engine and one Amplifier. A new voice never overlaps the old one (S-F049).
- **A FULL step is heard 44 samples after its dispatched offset.** The Amplifier first
  fades the old voice over 44 samples starting at *o*; the new voice starts at *o* + 44
  with a fresh attack, whether or not a voice was sounding. End to end, a step dispatched
  at (block *b*, offset *o*) is heard at sample 64·*b* + *o* + 44, about 1.0 ms late at
  every tempo (S-F050).
- **HALF only retriggers the envelope, and only sometimes.** It acts only with the
  envelope setting `bRetriggerMode` on and a voice already sounding; otherwise it does
  nothing at the player. **RELEASE** acts only while the envelope is in attack or hold
  (S-F050).
- **Last dispatch per block wins.** The player keeps one trigger latch per track per
  block, so of several triggers in one block only the last one counts. The double step 0
  of a loop-end pattern switch (S-F047) gives **two onsets only if the wrap offset is 19 or
  less** (S-F051).

The first guess (hypothesis S-H011: "the player starts the sample, or a partial retrigger,
at exactly the dispatched offset") was **refuted in part**. What is true is written
above and below.

## Terms

| Short name | Object | Role here |
|---|---|---|
| PPM | PlayerParameterManager | the track's player receiver; holds the one trigger latch |
| PU | PlayerUnit (RTTI `10PlayerUnit`) | renders the track's voice |
| Amplifier | RTTI `9Amplifier` | the envelope: attack, hold, release and the 44-sample close fade |
| TrackUnit | per-track mixer unit | calls the PlayerUnit every block |

Trigger types (see [trigger-types.md](trigger-types.md), S-F041–S-F043; names `likely` or
`guess` as there): **15 FULL**, **11 HALF**, **8 PARAM** (locks only), **0 RELEASE**, and
12, 9, 10. At the player, 12 behaves like 15, 9 like 11, and 10 like 8.

## Where it sits

```mermaid
flowchart TD
  SEQ["Sequencer processBlock → processStep<br/>→ dispatcher 0x199ae0 (offset o, StepData)"] --> RT["per-track receiver table (E-F193)"]
  RT --> PPM["PPM slot 3 0x1565f8<br/>latch +0x2c0 / +0x2c4 / +0x2c8 (overwritten), sets PU+0x149"]
  RT --> FX["Insert FX managers → Ducker trigger table (E-F197–E-F201)"]
  RT --> OTH["LFO, TrackUnit, MIDI formatter"]
  TU["TrackUnit::processBlock 0x1ca58c<br/>calls PlayerUnit on its main buffer (+0x43c)"] --> R
  subgraph R["PlayerUnit render 0x167c00 (slot 5), once per block"]
    A["if PU+0x149: PPM apply 0x15f5cc, clear +0x149"] --> E{"no voice and nothing pending?"}
    E -- "yes" --> RET["early return @0x167ea4<br/>(no render, no output write)"]
    E -- "no" --> V["voice render 0x167710"]
    V --> AMP["Amplifier render 0x167924"]
    AMP --> OUT["copy to ch0 / ch1 (overwrite)"]
  end
  PPM -. "latched until the next render" .-> A
```

The dispatcher, its gating by track type and mute, and the receiver table are on
[stepdata-and-locks.md](stepdata-and-locks.md) and [trigger-types.md](trigger-types.md).
How step offsets are computed is on [step-timing-and-swing.md](step-timing-and-swing.md).

## The player chain (S-F049)

TrackUnit::processBlock (`0x1ca58c`, calls at `0x1ca800`–`0x1ca824`) calls the
PlayerUnit (TrackUnit+0xcc) on the TrackUnit main buffer (+0x43c). PlayerUnit: vtable
`0x84a788`, constructor `0x162f10`, `new 0x1f0`; slot 3 prepareToPlay `0x166338`, slot 5
render `0x167c00`.

**Render** (`0x167c00`), once per block:

1. If PU+0x149 is set (by PPM slot 3), run the PPM apply (`0x15f5cc`, called at
   `0x167e70`) and clear +0x149. Clear +0x188.
2. **Early return** at `0x167ea4` when there is no voice (+0x94 = 0) and +0x1bc, +0x1b0
   and +0x154 are all −1: no voice render, no Amplifier, no output write.
3. Otherwise: voice render (`0x167710`), then Amplifier render (`0x167924`), and the
   result is copied to ch0 and ch1 (overwrite, not add).

**Trigger procedures** (named from their task RTTI strings). Each clamps the offset to
0 ≤ *o* < block size:

| Address | Name | Stores |
|---|---|---|
| `0x1637c8` | `trigger_PUnit` | +0x14c = 1, +0x150 = *o* |
| `0x1641a4` | `triggerAmp_PUnit(int,bool)` | +0x188 = 1, +0x18c = *o*, +0x1a0 = full |
| `0x16392c` | `stop_PUnit(int,bool)` | +0x1a4, +0x1ac = *o* |

**Amplifier** (constructor `0xc84e8`, process `0xc9068`). States:

| State | Stage | Law |
|---|---|---|
| 0 | idle | writes 0 |
| 1 | attack | linear |
| 2 | hold | × volume |
| 3 | release | linear, at least 44 frames |
| 4 | close | linear fade, gain −= g0 / 44 per frame for 44 frames |

The close length, Amplifier+0x130 = **44**, is a constructor literal (at `0xc860c`) and
is not changed by prepareToPlay. PlayerUnit prepareToPlay asserts fs = 44,100; block
sizes 32…512 all give 44.

## The voice onset law (S-F050)

**FULL (15, 12) at offset *o*.** The render calls Amplifier close (`0xc9bc0`) at *o* and
takes

```math
\text{iCloseSample} = o + 44
```

from `0xc9c10`, stored in PU+0x154 (voice) and PU+0x18c (Amplifier). The old voice fades
over 44 frames from *o*, and the new voice starts at *o* + 44 with a fresh attack,
whether or not a voice was sounding:

| Offset *o* | New voice starts at |
|---|---|
| 0…19 | block *b*, index *o* + 44 |
| 20…63 | block *b*+1, index *o* − 20 |

**Exception: Amplifier already closing** (state 4). Then iCloseSample = 44 counted from
the block start, whatever *o* is. A FULL at offset 50 or 60 then starts at 44, before its
own offset.

**First frame.** The new voice's first frame is sample **start + 1** (checked at starts
0, 5, 37 and 1000). The sample reader maps start to slot 0, so the +1 comes from the
Scratch time-stretch engine; the exact instruction is `likely`.

**Other types at the player:**

| Type | Condition | Effect |
|---|---|---|
| 11 HALF, 9 | `bRetriggerMode` on (AmpEnvelopeData), voice sounding, attack index 0 | Amplifier-only retrigger at *o*: back to hold, sample position kept; inaudible |
| 11 HALF, 9 | `bRetriggerMode` on, voice sounding, attack index > 0 | close at *o*, attack from *o* + 44, sample position kept |
| 11 HALF, 9 | `bRetriggerMode` off, or no voice (early return) | no effect (same as 8 / 10) |
| 8 PARAM, 10 | any | no voice change |
| 0 RELEASE | Amplifier in attack or hold (`0xc9be4`) | release from *o* |
| 0 RELEASE | Amplifier closing | dropped (not deferred) |
| 0 RELEASE | track idle | nothing |

**End to end.** With the real Sequencer processBlock driving the real dispatcher, PPM and
PlayerUnit (120 dispatched steps at 220 and 157.3 BPM), a step dispatched at (block *b*,
offset *o*) is heard at

```math
\text{onset sample} = 64\,b + o + 44
```

i.e. about 1.0 ms after its dispatched position, at every tempo (S-F050).

**Domain** of these laws (what was emulated): pitch 0 (Scratch engine), loop off, PPM
mode 0, infinite hold, linear curves, no LFO and no lock-4 volume, sample end never
reached, no scene crossfade (PU +0x1b4 / +0x1bc), stop mode 2 not run. The sample store
was synthetic and laid out by hand. Outside this domain the laws are open (S-H039).

## Several triggers on one track (S-F051)

- **Last dispatch in a block wins.** PPM slot 3 (`0x1565f8`) overwrites its single latch
  (+0x2c0 / +0x2c4 / +0x2c8) unconditionally, and the render applies it once. Examples:
  FULL at 10 + FULL at 40 → one voice, at block *b*+1 index 20. FULL at 5 + HALF at 30 →
  no voice start.
- **The double step 0** of a loop-end switch (S-F047: FULL at the wrap offset *o* in block
  *b*, FULL at 0 in block *b*+1):
  - *o* ≤ 19: **two onsets**, at (*b*, *o* + 44) and (*b*+1, 44). The first voice is
    heard for 20 − *o* frames before its own fade. **Measured on a unit (S-F063):** every
    switch wrap came 50 samples late (so *o* ≈ 14), with a quiet copy of the sample start
    61–62 samples before the main attack, where the model puts it 50 samples before
    (that position would mean *o* ≈ 2–3; not resolved). **Resolved with a sharp-onset
    sample (S-F065, `likely`):** with a kick, the copy leads the main attack by 48–49
    samples where the lateness is 48–52 (*o* ≈ 12–16, as the model says), so S-F063's 61–62
    came from the soft-onset sample used there. *o* changes from switch to switch with the
    switch's position.
  - *o* ≥ 20: the first iCloseSample is overwritten; the only onset is (*b*+1, 44).
    On the unit, wraps 41–45 samples late (*o* ≈ 19–23) showed no early copy (S-F065; at *o* ≈ 19
    the model's copy lasts about one frame).
  - *o* ≥ 21: the second close restarts the 44-frame count without recomputing the
    step, so the old voice's gain runs below zero, to (*o* − 64)/44. At *o* = 30 it goes
    from +0.2045 to −0.7727, so the old voice is briefly heard phase-inverted. Whether this
    is audible on the device is a `guess`.
- **Offset 63:** onset at block *b*+1, index 43.

## Link to the effects: triggers and the Ducker

The same dispatch that reaches the player also reaches the track's Insert FX managers.
That path was established in the effects research and is documented on
[../effects/ducker.md](../effects/ducker.md#the-trigger-path); the findings are in the
[effects findings ledger](../../research-notes/F-effects/findings-ledger.md):

- **E-F193:** one sender chain, the Sequencer's per-track receiver table
  (Sequencer+0x1d0), read only by the dispatcher `0x199ae0`.
- **E-F194:** the type passed to the Insert managers is the step's stored type, except
  that a **muted** track sends 8 to them; MIDI tracks skip them.
- **E-F195:** the sample offset of a trigger, clamp(trunc(n·Δ/L), 0, n−1), 0…63.
- **E-F196:** one dispatch per programmed step in the block; at most one (flag, offset)
  per track row survives a block, and the later dispatch wins. This is the FX-side
  counterpart of S-F051's single player latch.
- **E-F197:** a Ducker ducks on every FULL or HALF of its source track, not on PARAM,
  RELEASE, a muted source or MIDI tracks.
- **E-F198–E-F201:** the trigger table has 16 rows, one per track; FX1 and FX2 of a
  track share a row; the Sequencer runs before all 32 Insert processors and the table is
  cleared after them, once per callback.

Note the difference from the player: a HALF step always reaches the Ducker (E-F197), but
at the player it does nothing unless `bRetriggerMode` is on and a voice is sounding
(S-F050). Whether the 44-sample voice delay is matched or compensated on the FX or MIDI
paths was not established.

## 1.60 addresses

| Address | Name (research label) | Role |
|---|---|---|
| `0x199ae0` | dispatcher | sends a step to the track's receivers |
| `0x1565f8` | PPM slot 3 | trigger latch; sets PU+0x149 |
| `0x15f5cc` | PPM apply | applies the latch at the start of the render |
| `0x1ca58c` | TrackUnit::processBlock | calls the PlayerUnit |
| `0x162f10` | PlayerUnit ctor | `new 0x1f0`, vtable `0x84a788` |
| `0x166338` | PlayerUnit prepareToPlay (slot 3) | asserts fs = 44,100 |
| `0x167c00` | PlayerUnit render (slot 5) | apply, early return, voice and Amplifier render |
| `0x167710` | PlayerUnit voice render | compares iCloseSample with the block size |
| `0x166dc4` | PlayerUnit render next instrument trigger | old voice to iClose, then the new voice |
| `0x167350` | PlayerUnit voice block render | normal path |
| `0x167924` | PlayerUnit Amplifier render | runs the Amplifier |
| `0x1637c8` | `trigger_PUnit` proc | voice trigger |
| `0x1641a4` | `triggerAmp_PUnit` proc | Amplifier trigger |
| `0x16392c` | `stop_PUnit` proc | release / stop |
| `0x163570` | `setAudioSource_PUnit` proc | |
| `0xc84e8` | Amplifier ctor | close length 44 (literal at `0xc860c`) |
| `0xc9068` | Amplifier process | state machine |
| `0xc9bc0` | Amplifier closeAt | starts the close at *o* |
| `0xc9be4` | Amplifier releaseAt | release only in attack / hold |
| `0xc9c10` | Amplifier closeSample | iCloseSample = *o* + 44, or 44 when closing |
| `0xc97dc` | Amplifier trigger | |
| `0xc862c` / `0xc87b0` / `0xc8894` / `0xc8a68` | Amplifier attack / hold / release / close stages | |
| `0x3492f8` | envelope volume index → gain | |
| `0x348898` | envelope attack index → samples | |
| `0x12cd0` | static initialiser | Scratch engine cubic constants |
| `0xe0d10` | TimeStretchScratch cubic render | |

## Quirks and edge cases

- **Every FULL is 44 samples late** (≈ 1.0 ms at 44.1 kHz), at every tempo (S-F050).
- **A FULL can start before its own offset** when the Amplifier is already closing: the
  new voice starts at index 44 of the block (S-F050).
- **HALF is often silent:** without `bRetriggerMode`, on an idle track, or with attack
  index 0 it changes nothing audible (S-F050).
- **RELEASE while closing is lost,** not deferred (S-F050).
- **Only the last trigger in a block counts** at the player (S-F051).
- **Double step 0:** two onsets only for wrap offsets 0…19; for offsets 21…63 the old
  voice's gain overshoots below zero (S-F051).

## Checked on a unit (2026-12-16)

Output 1 of one 1.60 unit was recorded at 44.1 kHz (scope `physical-unit`, not reviewed by
the loop's critic; recordings not published).

- **The 44-sample fade and hand-over hold** (S-F061, `confirmed` on the unit). A one-shot
  track was retriggered by a pad while its sound was still playing, and each recording was
  compared with a single hit (transport stopped). In the 7 double hits with the most old-voice energy the old voice fades along a linear ramp
  of 44.4 ± 1.3 samples (43–47). The new voice starts where the ramp ends, −1.3 ± 1.5
  samples.
- **Not measured on the unit:**
  - the absolute 44-sample delay after the dispatch, which needs a timing reference shared
    with the unit;
  - the "start + 1" first frame.
  That track's pitch was not read, so the check may lie outside the emulated domain
  (pitch 0).
- **Pad hits while stopped land at a fixed offset in the block** (S-F062): the gaps between
  two pad-triggered voices, with the transport stopped, were whole numbers of 64-sample blocks
  in 10 of 10 cases. Such a hit therefore lands at the same offset in its block every time. A sequenced step instead keeps the offset *o* it was
  dispatched at.
- **The double step 0 at a pattern switch** (S-F047, S-F051) was not settled on the unit:
  - The new pattern's grid started 44–59 samples after the old 16th, inside one block.
  - The cross-check that the start falls on a block boundary scattered (SD 14 samples).
  - The recorder's clock was not locked to the unit's (63 ppm apart).
  See the [ledger](../../research-notes/S-sequencer/findings-ledger.md).

## Validation evidence

- **Static** (S-F049): 91 instruction assertions; report sha256 `3ccba644…c0b4`. The review
  read the key routines independently and re-ran the harness with the same hash.
- **Onset law** (S-F050): E1, 480 cases (16 offsets × types 15, 12, 11, 9, 0 × idle and
  sounding × 3 envelope settings), every output frame compared as raw bits; E4, 144 cases
  through the real sample reader (`0xbfa28`), BufferedAudioSource (`0xbfbe8`) and converter
  (`0xbc290`). 0 mismatches against the model. The review added 60 schedules on the real
  read path.
- **Several triggers** (S-F051): E2, 112 cases; E2x, 320 random schedules (seeds 77 and 78);
  E5, 128 closing-law cases. The review added 600 random schedules on 4 seeds and 10 edge
  cases. All 0 mismatches.
- **End to end** (S-F050): the real Sequencer and dispatcher feeding the real PPM and
  PlayerUnit; 220 BPM (2,780 blocks, 60 dispatches, 37 voice starts) and 157.3 BPM (3,885
  blocks, 60 dispatches, 37 voice starts). Every output frame and voice start matched.
- **Refuted alternatives:** onset at the offset with no close delay (wrong in 32 of 32
  cases), onset at the block start (32 of 32), first latch wins (12 of 32), first frame =
  start (32 of 32), hard cut at *o* instead of a 44-frame fade (16 of 32).
- **Stand-ins:** the sample reader's source (a synthetic stereo sample), the playback and
  envelope data, the tempo provider. In E4 the real read path was used.

## Unknowns

- The laws outside the tested domain: pitch ≠ 0, loop on, PPM modes 1/2, the other
  time-stretch engines, sample end reached, LFO or lock volume, non-linear curves (S-H039).
  Pitch ≠ 0 with TIME STRETCH OFF (the pitch law and the resampling engine), for a fresh voice at
  a constant pitch played forward, is now covered in
  [sample-player/README.md](../sample-player/README.md) (emulated results reviewed by the worker/critic
  loop, 2026-12-16). The engine's state carries from one voice to the next (A-F015, A-F016); a voice
  after one at another pitch, pitch 0 included, is modelled bit-exact for constant pitches (A-F018), but that
  model is not published yet (A-H016).
- A stale Amplifier retrigger after a HALF on an idle track, reached through a scene
  crossfade or stop mode 2 (S-H038, `guess`).
- Whether the double step 0 and the negative-gain overshoot are audible on the device. A first
  unit check (2026-12-16) was inconclusive; it needs one sustained track alone and a recording
  clocked from the unit.
- Whether the 44-sample delay is compensated on the FX or MIDI paths.
- Parameter locks at trigger time: in progress, see below.

## In progress: parameter locks at trigger time (S-H012)

> **Not confirmed.** Nothing in this section is in the findings ledger. It summarises
> the open research cycle on hypothesis S-H012 (status `testing`). The worker's results
> were challenged by a review round and answered in a second worker round, but there is
> no second review and no decision yet. Treat every rule below as provisional.

**The question.** When a step carries parameter locks, when does each locked value act,
and what happens to the parameter on the next steps of the track that do not carry the
lock: does it revert, stay, or depend on the next step's type?

**What was tested.**

- A static map of where each receiver family stores, uses and clears a lock: the
  player (lock slots 0–7), the LFO (8, 9), the TrackUnit (13 volume, 14 pan, 15 send),
  the Insert FX managers (23–34) and the MIDI formatter.
- Emulation E1: the real dispatcher and real receivers on 600 random sequences (3,043
  dispatches), compared after every dispatch and every block with an independent model;
  0 mismatching sequences.
- In-block timing: 64 cases on the real TrackUnit output (volume and pan) and 64 cases
  on the real player output (attack and volume).
- End to end: the real Sequencer playing a 16-step pattern with locks on 10 steps, at
  220 and 180 BPM (64 dispatched steps), plus a stop → start and a pattern switch after
  a locked step.
- Second round: 284 within-block / across-block cases (E4), a stop → start with the real
  player behind the real stop (E5), and a scene switch for the LFO (E6). All 0
  mismatches against the model.

**Provisional result: no single rule.** The worker's verdict is "refuted in part". The
per-family rules as restated in round 2:

| Family | Within one block | Across blocks |
|---|---|---|
| TrackUnit 13–15 | the last dispatch wins: every dispatch clears the lock, so a lock followed by an unlocked dispatch is lost (its offset survives) | the locked value is used until the next dispatch of any type, then reverts from that block's start |
| Player 0–7 | lock flags accumulate; the latch keeps the last dispatch's type | start / loop / length locks wait for the next voice start (FULL or 12), even across stop → start; a RELEASE drops them. Pitch, envelope and volume locks are one-shot |
| LFO 8, 9 | locks accumulate while a switch is pending; each dispatch moves the switch to its own offset | the first unlocked dispatch after the lock is in effect reverts it |
| Insert FX 23–34 | locks accumulate; the manager sends them for the whole block | the next manager update after a later dispatch sends the effect's own (unlocked) values again; if no effect is pending the flags are kept |
| MIDI formatter | flags accumulate until a FULL consumes them | same |

Provisional timing results: a TrackUnit lock takes effect at *o* + 1 (a ramp from *o*)
and reverts at the block start; a player lock acts with the voice at *o* + 44 (as S-F050);
an LFO lock switches at *o*, at *o* + 44 when the step retriggers the LFO, or in a later
block; an FX lock acts for the whole block that contains the step. Envelope locks on a
PARAM step were never heard. The decode value22 / 2097151 was found to hold only for
slots 5–8 and the FX slots; slots 0–4, 9 and 13–15 and the MIDI ordinals pass the raw value (as already in S-F033, S-F037,
S-F038; see [stepdata-and-locks.md](stepdata-and-locks.md)).

**Where it stopped.**

- The worker's second round answered the review's objections: the LFO and FX revert
  rules were restated, the stop path was corrected, and a stop → start test with the real
  player was added. No second review of that round has been recorded, so none of it is
  promoted.
- Not established: whether a pitch lock on a PARAM step is audible (inconclusive in the
  test rig); the scene-switch behaviour of the player, TrackUnit and FX locks (static
  reading only; only the LFO was emulated); whether a stop with live sampling or
  recording active reloads a sample and so resets player locks; FX-internal smoothing
  (the FX processor was a recording stand-in).
- The model [tools/seq/lock_persist.py](../../tools/seq/lock_persist.py) is published
  with the other models, but it backs this unconfirmed hypothesis. It needs two FX lookup
  tables that its caller reads from your own copy of the 1.60 application.

## Model

[tools/seq/voice_trigger.py](../../tools/seq/voice_trigger.py): own code, no firmware
bytes, pure Python. Classes `Amp` (the Amplifier: `close_at`, `release_at`, `trigger`,
`frame`) and `Player` (one track: `dispatch(offset, type)` latches a trigger, `render()`
renders one 64-sample block). It covers the domain above: 44.1 kHz, 64-sample blocks,
PPM mode 0, pitch 0, loop off, infinite hold, linear curves, no LFO, no scene crossfade.
The three small envelope tables (attack, hold and release index to time) are read at run
time from your own copy of the 1.60 application with `load_tables(path)`; the model
stores no firmware bytes. The harness that checked it is `H011_voice_trigger.py` in
[tools/seq/verify/](../../tools/seq/verify/) (reference only).
