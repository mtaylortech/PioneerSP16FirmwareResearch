# Track LFO in firmware 1.60

What the per-track LFO (TRACK MENU › LFO) does to a sample voice, measured on a physical SP-16 running firmware
1.60: the parameters and their MIDI CCs, the speed law with and without SYNC, the shapes, the retrigger modes, and
what DEPTH means on the destinations measured so far. Everything here comes from listening to the outputs of one
unit (output 1 in rounds 4–5, both outputs in rounds 6–7). Only the CC side has been checked against the code (round 7);
the `LfoProcessor` itself and its `speedRemap` table are still tracked as A-H012.

**Scope: firmware 1.60 only, one unit, two samples (a synth loop on track 10, a short loop on track 9).** No firmware bytes, disassembly or decompiled listings are
reproduced here. Read [DISCLAIMER.md](../../DISCLAIMER.md) first.

**Review status.** These are physical-unit results from rounds 4–6 of the 2026-12-16 unit sessions
(A-F108–A-F110, A-F114–A-F118, A-F120 and A-F123–A-F126), plus round 7 (A-F140–A-F145, whose write-up was checked once by an independent reader against the analysis outputs). The worker/critic research loop does not touch the unit, so they were **not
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
  Round 6 used a steadier voice: a short sustained loop on track 9 (1,216 frames, HOLD INF), with levels taken as
  RMS over exactly one loop period, and recorded both outputs, so pan is read from the left/right ratio.

## Parameters and MIDI

| Parameter | Values | MIDI (track channel) | Notes |
|---|---|---|---|
| DESTINATION | NONE, or one of the list [below](#destinations) | — | default NONE |
| SHAPE | SINE, TRIANGLE, SAW, SQUARE, PULSE25, PULSE12, RANDOM | — | A-F110 |
| SPEED | 0–127 (free), or a length in 16ths with SYNC on | CC 60, one to one (A-F108); with SYNC on, CC 60 picks entry ⌊CC × 12/128⌋ of the 12-entry sync list (A-F124) | |
| DEPTH | −64…+63 | CC 61 = DEPTH + 64 (A-F108) | negative inverts |
| PHASE OFFSET | 0–99 | CC 62 = v sets ⌊99v/127⌋ (A-F145, read on screen; the code's range is 0–99) | effect on the waveform not measured |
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
tempo (at 120 BPM: 1 → 0.1250 s, 2 → 0.2500 s, 4 → 0.4999 s, 16 → 2.0004 s; confirmed). The list has exactly 12
entries, and CC 60 = v picks entry ⌊v × 12 / 128⌋ (all 128 values read on screen, A-F124, confirmed):

| CC 60 | 0–10 | 11–21 | 22–31 | 32–42 | 43–53 | 54–63 | 64–74 | 75–85 | 86–95 | 96–106 | 107–117 | 118–127 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SPEED shown | 1/2 | 1 | 2 | 3 | 4 | 8 | 12 | 16 | 32 | 48 | 64 | 128 |

There is no 6, 24 or 96 (the earlier 15-entry guess was wrong). Turning SYNC on or off converts the stored value
with a different rule from CC input: free 32 → 3 and free 21 → 2 on the way in, sync 2 → 23 and sync 1 → 12 on the
way out. So the toggle rounds differently from CC input (`likely`); round(v × 11/127) and round(k × 127/11) fit,
but so do round(v × 12/128) and round(k × 128/11) (`guess`, two points each way). The free value is not kept.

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
speeds; round 6 timed it against each note's own sound onset at SPEED 32 and found the restart within a few ms of
it (A-F123). The code names an `UpSawtoothWave`, but SAW falls on volume; where the sign flips is not known.

## Modes (A-F115, A-F123; `likely`)

- **Trigger:** each note restarts the LFO at the note's sound. Round 6 (A-F123, three takes, 27 notes 0.48–2.44 s
  apart, on pan and on volume) found the restart within 0.6 ms (pan) and 4.4 ms (volume) of each sound onset. Round
  5's one take, where the restarted sine sat at 51° (0.15 s early) at the second note's sound, did not recur; what
  made it differ is not known.
- **Free:** the LFO runs on through new notes: the phase was 113° before the second note and 113° after it.
  Where Free starts after a project load, or after a stop, was not checked.
- **Sample & Hold:** one value is held for the whole of each note (s = +0.08 for the first note, −0.75 for the
  second). Whether the held value is the free-running LFO sampled at the note or a random value is not known.
- **Free mode and START:** see A-F143 below; in Free mode a note picks up whatever value the running LFO has (`likely`).
- **Trigger On** (Full / Full & Half) was not tested. It probably matches the sequencer's FULL and HALF trigger
  types (`guess`).

## What DEPTH does, per destination (`likely`, one take each)

| Destination | Swing at DEPTH d | Evidence |
|---|---|---|
| MIXER VOLUME | ±2·d volume steps, fixed (not scaled by the track volume), clipped at 0 and at 127 | volumes 16, 32, 48, 100 (A-F109, A-F116, A-F125; uses the square law A-F106) |
| MIXER PAN | ±d pan steps (positive d possibly one step wider at +32 and +63); balance law on both outputs | d = ±12, +32, ±63; both outputs in round 6 (A-F117, A-F120) |
| AMP ENVELOPE VELOCITY | **no effect**, on a voice whose level does follow the VELOCITY setting (VELOCITY 64; incoming note velocity has no effect, S-F071) | d = +32, a 9 s note and 20 short notes (A-F140; settles A-F126) |
| PLAYBACK LENGTH | the region end moves ≈ 19 frames per DEPTH step on the test track (−145 / −303 / −607 frames at d = −8 / ±16 / −32), linear in d; the scale's basis (loop body, LENGTH or fixed) is open | A-F141 |
| PLAYBACK LOOP START | the loop shortens in **both** half-cycles (up to 303 frames at \|d\| = 16); +16 and −16 gave the same trace | A-F142 |
| PLAYBACK START | sampled at note-on: no effect in Trigger mode with SINE and PHASE OFFSET 0 (the LFO is 0 at each note); in Free mode the start point varies by hundreds to over 2,000 frames; scale not resolved | A-F143 |
| AMP ENVELOPE HOLD | no change in note length (HOLD 32, Free mode, d = +16) | A-F144 |
| PLAYBACK PITCH | ±d × 3/8 semitone, so ±24 semitones at d = 64 | d = 2, 12, 63 (A-F118) |

- **Sign.** For positive DEPTH the first half-cycle of SINE raises the volume, moves the pan right and raises the
  pitch. Negative DEPTH gives the mirror image.
- **Steps.** Volume moves in whole volume steps and pan in 1/64 steps of the falling output's gain (both outputs, A-F120). Whether pitch moves in
  steps finer than 0.1 semitone was not resolved.
- **Pan law (A-F120).** The same law as the PAN knob (CC 10): at p steps right the left output is (64 − p)/64 of
  full level and the right stays at full level; to the left the mirror image. Centre is full level on both sides.
  The last step is full off: CC 10 = 127 leaves the left output at 0.0002, and DEPTH +63 swung the pan ±64
  (both outputs reach ≈ 0 at the extremes; A-F117's 0.004–0.009 floor on output 1 fits this).
- **Volume at the top (A-F125).** At track volume 100 with DEPTH +32 the volume rises to 127 and stays flat while
  the sine is above it (≈ 1.5 s of a 4.1 s cycle), and falls to ≈ 35–36 at the trough. It clamps; it does not wrap.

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

Measured: MIXER VOLUME, MIXER PAN, PLAYBACK PITCH, LENGTH, LOOP START and START. AMP ENVELOPE VELOCITY and
HOLD showed no effect (A-F140, A-F144). Not measured: ATTACK, RELEASE, SEND AMOUNT, the FX parameters and MIDI CC1/CC2. For the FX parameters see H068 in
[open-questions.md](../open-questions.md#effects).

## Open questions

- The speed law in the code (`speedRemap`, table or formula). (The SYNC list is now complete, A-F124.)
- What made round 5's one Trigger take restart 0.15 s early (A-F115); it did not recur in 27 notes (A-F123).
- Free mode's start point; what Sample & Hold samples; Trigger On; what PHASE OFFSET does to the waveform.
- The remaining destinations (ATTACK, RELEASE, FX, MIDI CC, SEND AMOUNT). The scale of LENGTH and START, and why LOOP
  START is rectified. Why VELOCITY and HOLD have no audible effect (the code path was not traced).
- Pitch steps; whether positive pan DEPTH is really scaled by 64/63.
- The update rate (per 64-frame block or per sample).
