# Track LFO in firmware 1.60

What the per-track LFO (TRACK MENU › LFO) does to a sample voice, measured on a physical SP-16 running firmware
1.60: the parameters and their MIDI CCs, the speed law with and without SYNC, the shapes, the retrigger modes, and
what DEPTH means on three destinations. Everything here comes from listening to output 1 of one unit; none of it
has been checked against the code yet (the `LfoProcessor` and its `speedRemap` table are tracked as A-H012).

**Scope: firmware 1.60 only, one unit, one sample.** No firmware bytes, disassembly or decompiled listings are
reproduced here. Read [DISCLAIMER.md](../../DISCLAIMER.md) first.

**Review status.** These are physical-unit results from rounds 4 and 5 of the 2026-12-16 unit sessions
(A-F108–A-F110, A-F114–A-F118). The worker/critic research loop does not touch the unit, so they were **not
re-run** by the loop. Each round was checked once by an independent reader against its analysis outputs. Most
points rest on one take.

## How to use this page

- **Labels.** **confirmed** = read on the unit's screen, or measured with a margin well beyond the error;
  **likely** = strong evidence, not proven (often one take); **guess** = plausible. Unlabelled statements are
  confirmed.
- **Finding IDs.** `A-F1xx` IDs point to the scrubbed ledger
  [research-notes/AE-sample-player/findings-ledger.md](../../research-notes/AE-sample-player/findings-ledger.md),
  which records the method and the numbers. The open question is A-H012 in
  [hypotheses.md](../../research-notes/AE-sample-player/hypotheses.md). The captures are listed in
  [unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md).
- **How it was measured.** The test voice is a looped synth sample on track 10, started by MIDI. Each take is
  divided by a depth-0 reference take with the same note timing (10 ms RMS envelopes; for pitch, 46 ms chunks
  matched against the source at a grid of rates). On volume, the LFO value s (−1…+1) is read back as
  s = (V·√g − V) / (2 · DEPTH), for track volume V and gain ratio g, which assumes A-F106's square law.

## Parameters and MIDI

| Parameter | Values | MIDI (track channel) | Notes |
|---|---|---|---|
| DESTINATION | NONE, or one of the list [below](#destinations) | — | default NONE |
| SHAPE | SINE, TRIANGLE, SAW, SQUARE, PULSE25, PULSE12, RANDOM | — | A-F110 |
| SPEED | 0–127 (free), or a length in 16ths with SYNC on | CC 60, one to one (A-F108); with SYNC on, CC 60 picks from the sync list (A-F114) | |
| DEPTH | −64…+63 | CC 61 = DEPTH + 64 (A-F108) | negative inverts |
| PHASE OFFSET | 0… | CC 62 ([MIDI implementation](../midi-implementation.md)) | not measured |
| SETTING › Mode | Trigger, Free, Sample & Hold | — | A-F115 |
| SETTING › Trigger On | Full, Full & Half | — | not measured |
| SYNC | on / off | — | A-F114 |

The defaults seen on the test track were DESTINATION NONE, SINE, SPEED 21, DEPTH 63, PHASE OFFSET 0, Trigger,
Trigger On Full, SYNC off.

## Speed

**Free (SYNC off), A-F108.** SPEED sets the period, not the rate. From SPEED 24 up the period is
T ≈ ((SPEED + 1) / 32)² s, within 3.5 % (within 0.5 % from 40 up); below 24 the formula fails (`likely` as a
formula; the measured points are confirmed).

| SPEED | 0 | 8 | 16 | 24 | 32 | 40 | 48 | 56 | 64 | 80 | 96 | 112 | 127 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| period (s) | 0.0625 | 0.1257 | 0.3155 | 0.6317 | 1.0743 | 1.6433 | 2.3402 | 3.1626 | 4.1079 | 6.3913 | 9.1678 | 12.4585 | 15.9932 |

Whether the firmware uses a table or a formula (`speedRemap`, A-H012) is not known.

**SYNC on, A-F114.** SPEED becomes a length in sixteenth notes, and the period is that many 16ths at the project
tempo (at 120 BPM: 1 → 0.1250 s, 2 → 0.2500 s, 4 → 0.4999 s, 16 → 2.0004 s; confirmed). The values read on screen
for CC 60:

| CC 60 | 0, 8 | 16 | 24 | 32, 40 | 48 | 56 | 64, 72 | 80 | 88 | 96, 104 | 112 | 120, 127 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SPEED shown | 1/2 | 1 | 2 | 3 | 4 | 8 | 12 | 16 | 32 | 48 | 64 | 128 |

Values between the reads were not checked. The steps are uneven, so the list probably has entries that were
skipped (a 15-entry list 1/2, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128 fits the reads; `guess`).
Turning SYNC on converts the stored SPEED to a nearby sync value (32 → 3, 21 → 2), and turning it off converts back
(sync 2 → SPEED 23), so the free value is not kept (`likely`).

With the transport running, a synced LFO in Trigger mode still starts at the note (`likely`, two notes) (phase +2° and +5° in two notes
that were not on the beat grid), not on the bar or beat.

## Shapes (A-F110, on volume, `likely`)

| SHAPE | Measured shape |
|---|---|
| SINE | starts at 0 and rises |
| TRIANGLE | starts at 0 and rises |
| SAW | starts at +1 and falls through the period |
| SQUARE | +1 for the first half, −1 for the second |
| PULSE25 | high (+1) for the first 25 %, low for the rest |
| PULSE12 | high (+1) for the first 12.5 %, low for the rest |
| RANDOM | holds a level and steps; looks like sample and hold (`guess`); the step times did not line up with the period |

In Trigger mode each note starts the LFO at phase 0 (A-F108), with a lag of about 3 ms seen at the fastest
speeds. The code names an `UpSawtoothWave`, but SAW falls on volume; where the sign flips is not known.

## Modes (A-F115, `likely`, one take each)

- **Trigger:** each note restarts the LFO. In the one take with a second note while the first voice still
  sounded, the restarted sine sat at 51° when the second note's sound began, not at 0°. That 0.15 s lead is not
  explained.
- **Free:** the LFO runs on through new notes: the phase was 113° before the second note and 113° after it.
  Where Free starts after a project load, or after a stop, was not checked.
- **Sample & Hold:** one value is held for the whole of each note (s = +0.08 for the first note, −0.75 for the
  second). Whether the held value is the free-running LFO sampled at the note or a random value is not known.
- **Trigger On** (Full / Full & Half) was not tested. It probably matches the sequencer's FULL and HALF trigger
  types (`guess`).

## What DEPTH does, per destination (`likely`, one take each)

| Destination | Swing at DEPTH d | Evidence |
|---|---|---|
| MIXER VOLUME | ±2·d volume steps, fixed (not scaled by the track volume), clipped at 0 | volumes 16, 32, 48 (A-F109, A-F116; uses the square law A-F106) |
| MIXER PAN | ±d pan steps; on output 1, full level from centre to hard left and (64 − p)/64 at p steps right | d = +12, −12, +63; output 1 only (A-F117) |
| PLAYBACK PITCH | ±d × 3/8 semitone, so ±24 semitones at d = 64 | d = 2, 12, 63 (A-F118) |

- **Sign.** For positive DEPTH the first half-cycle of SINE raises the volume, moves the pan right and raises the
  pitch. Negative DEPTH gives the mirror image.
- **Steps.** Volume moves in whole volume steps and pan in 1/64 steps of output 1's gain. Whether pitch moves in
  steps finer than 0.1 semitone was not resolved.
- **Pan at full depth.** At DEPTH +63 output 1 fell to about 0.004–0.009, a little below the 1/64 the law predicts at 63
  steps. Output 2 was not recorded, so its law (falling as the pan moves left) is only inferred by symmetry
  (`guess`).

## Destinations

The DESTINATION list on the unit (read from screen grabs, `confirmed` for what is listed here; a few screens
between the pages were not captured, so the list may not be complete):

- **NONE**
- **PLAYBACK:** PITCH, START, LOOP START, LENGTH
- **AMP ENVELOPE:** VELOCITY, ATTACK, HOLD, RELEASE
- **FX1** and **FX2**, each a list of effect parameters: 2 BAND EQ (B1/B2 Q, FREQUENCY, GAIN), CHORUS (RATE,
  WIDTH, PHASE, DELAY, MIX RATIO), COMPRESSOR (RATIO, ATTACK, RELEASE, THRESHOLD, OUTPUT GAIN, MIX RATIO), DELAY
  (TIME, FEEDBACK, HI CUT, MIX RATIO, …), DISTORTION (DRIVE, LO FREQ, HI FREQ, DYNAMICS, TONE, MIX RATIO), DUCKER
  (ATTACK, CURVE (ATTACK), RELEASE, CURVE (RELEASE), DEPTH, …), FLANGER (RATE, WIDTH, PHASE, DELAY, FEEDBACK, MIX
  RATIO), LO-FI (PREAMP, REDUCTION, BIT DEPTH, CUTOFF, RESONANCE, MIX RATIO), MULTI MODE FILTER (CUTOFF, GAIN,
  RESONANCE, GLIDE, MIX RATIO), PHASER (RATE, WIDTH, PHASE, FREQUENCY, FEEDBACK, MIX RATIO). No parametric EQ or
  reverb entries were seen in the FX1 part of the list.
- **MIDI CC1** and **MIDI CC2:** PARAMETER 1–6
- **MIXER:** VOLUME, PAN, SEND AMOUNT

Only MIXER VOLUME, MIXER PAN and PLAYBACK PITCH have been measured. For the FX parameters see H068 in
[open-questions.md](../open-questions.md#effects).

## Open questions

- The speed law in the code (`speedRemap`, table or formula) and the full SYNC list.
- Why Trigger mode restarted 0.15 s before the second note's sound in A-F115 (one take).
- Free mode's start point; what Sample & Hold samples; Trigger On; PHASE OFFSET.
- The other destinations (START, LOOP START, LENGTH, the envelope, FX, MIDI CC, SEND AMOUNT), and whether volume
  clips at the top (volume 127).
- Pan on output 2, and pitch steps.
- The update rate (per 64-frame block or per sample).
