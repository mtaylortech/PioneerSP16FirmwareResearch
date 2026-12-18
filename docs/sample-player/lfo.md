# Track LFO in firmware 1.60

What the per-track LFO (TRACK MENU › LFO) does to a sample voice, measured on a physical SP-16 running firmware
1.60: the parameters and their MIDI CCs, the speed law with and without SYNC, the shapes, the retrigger modes, and
what DEPTH means on the destinations measured so far. Everything here comes from listening to the outputs of one
unit (output 1 in rounds 4–5, both outputs in rounds 6–9; a MIDI track's MIDI output in rounds 8–9), and, from
round 8, the `LfoProcessor` and `PlayerUnit` code (A-F153–A-F159), which gives the speed law and the scale of most
destinations (FX conversions in F232; the Ducker, some Chorus and Flanger converters and reverse playback not
traced).

**Scope: firmware 1.60 only, one unit, two samples (a synth loop on track 10, a short loop on track 9).** No firmware bytes, disassembly or decompiled listings are
reproduced here. Read [DISCLAIMER.md](../../DISCLAIMER.md) first.

**Review status.** These are physical-unit results from rounds 4–6 of the 2026-12-16 unit sessions
(A-F108–A-F110, A-F114–A-F118, A-F120 and A-F123–A-F126), plus rounds 7 (A-F140–A-F145) and 8 (A-F146–A-F153, with
S-F072, S-F073 and F230 in the sequencer and effects ledgers) and 9 (A-F154–A-F157, S-F074, F231, F232). Round 8 corrects round 7: its HOLD take actually ran on
ATTACK (A-F146), and VELOCITY does work (A-F150). The worker/critic research loop does not touch the unit, so they were **not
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
  s = (V·√g − V) / (2 · DEPTH), for track volume V and gain ratio g, which assumes A-F106's square law. Round 11
  confirmed it on the unit for volumes 10–100 (A-F170), where the fader table is (i/100)² (A-F086); below 10 the
  table is in fixed dB steps instead.
  Round 6 used a steadier voice: a short sustained loop on track 9 (1,216 frames, HOLD INF), with levels taken as
  RMS over exactly one loop period, and recorded both outputs, so pan is read from the left/right ratio.

## Parameters and MIDI

| Parameter | Values | MIDI (track channel) | Notes |
|---|---|---|---|
| DESTINATION | NONE, or one of the list [below](#destinations) | — | default NONE |
| SHAPE | SINE, TRIANGLE, SAW, SQUARE, PULSE25, PULSE12, RANDOM | — | A-F110 |
| SPEED | 0–127 (free), or a length in 16ths with SYNC on | CC 60, one to one (A-F108); with SYNC on, CC 60 picks entry ⌊CC × 12/128⌋ of the 12-entry sync list (A-F124) | |
| DEPTH | −64…+63 | CC 61 = DEPTH + 64 (A-F108) | negative inverts |
| PHASE OFFSET | 0–99 | CC 62 = v sets ⌊99v/127⌋ (A-F145, read on screen; the code's range is 0–99) | start phase = OFFSET/100 of a cycle; a change jumps a running LFO there (A-F152) |
| SETTING › Mode | Trigger, Free, Sample & Hold | — | A-F115 |
| SETTING › Trigger On | Full, Full & Half | — | which sequencer steps retrigger (S-F073) |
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

**The code's law (A-F153, `static`):** period = 62.5 + 15,937.5 · (SPEED/127)² ms. It reproduces every column of the
table above to within 0.1 % (0 → 62.5 ms, 32 → 1.074 s, 64 → 4.110 s, 127 → 16.0 s). The ((SPEED + 1)/32)² fit is an approximation of
it.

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
  It restarts at PHASE OFFSET when the transport starts (at the pattern's first step after PLAY), and not at later
  steps or at STOP (A-F157; the code resets the phase there in every mode). In the code the reset comes from
  stopped → playing; with COUNT IN on it comes at bar 1 instead, and resuming from pause keeps the phase (A-F159,
  `static`). **On the unit (A-F173, round 12):** pause and resume left the phase unchanged, STOP did too, and each
  PLAY from stopped reset it. **Round 14 (A-F174, `likely`):** with COUNT IN = 1 BAR the reset came at bar 1, at the
  moment the unit sent FA, and the phase ran on unchanged through the PLAY press and the count-in.
- **Sample & Hold:** one value is held for the whole of each note (s = +0.08 for the first note, −0.75 for the
  second). The held value is the free-running LFO (phase from the transport start) sampled at each step: 31 of 31
  held values matched the sine to within 2 CC steps (A-F157).
- **Free mode and START:** see A-F143 below; in Free mode a note picks up whatever value the running LFO has (`likely`).
- **Trigger On** (S-F073, A-F153). Full retriggers on the track's FULL steps (type 15); Full & Half also on HALF
  steps (type 11). Muted steps never retrigger, and Free mode ignores the setting. On the unit, a MIDI track's
  pattern restarted the LFO at each of the track's own steps, and not at another track's, with either setting. 1.60
  code produces no HALF steps (S-F041–S-F043), so the two settings differ only on a pattern that already has them
  (`likely`).
- **PHASE OFFSET** (A-F152). Each restart begins at OFFSET/100 of a cycle: SINE at 0 starts at zero rising, 25 at the
  peak, 50 at zero falling, 75 at the trough (measured to within 0.1 % of a cycle). Changing PHASE OFFSET while the LFO
  runs jumps it to that absolute phase at once (measured in Free mode).

## What DEPTH does, per destination (`likely`, one take each; the round 8 rows also agree with the code, A-F153)

**The amplitude (A-F153, `static`).** DEPTH d gives an LFO amplitude A = round(100·d/63)/100 for d ≥ 0 and
round(100·d/64)/100 for d < 0: +63 and −64 give ±1.00, +32 gives 0.51, +16 gives 0.25. Each destination adds A ×
(wave value) times its own scale.

**When it is read.** VELOCITY, ATTACK, HOLD and RELEASE take the LFO's value once, at note start, and keep it for the
whole note (A-F149, A-F153). So in Trigger mode with SINE and PHASE OFFSET 0 they see 0 at every note and do nothing.
Use another shape, a PHASE OFFSET, or Free mode. VOLUME, PAN, SEND AMOUNT and the FX parameters follow the LFO every
64-frame block. START is sampled at note-on as well (A-F143).

| Destination | Swing at DEPTH d | Evidence |
|---|---|---|
| MIXER VOLUME | ±2·d volume steps, fixed (not scaled by the track volume), clipped at 0 and at 127 | volumes 16, 32, 48, 100 (A-F109, A-F116, A-F125; uses the square law A-F106, confirmed for 10–100 by A-F086 and A-F170) |
| MIXER PAN | ±d pan steps (positive d possibly one step wider at +32 and +63); balance law on both outputs | d = ±12, +32, ±63; both outputs in round 6 (A-F117, A-F120) |
| AMP ENVELOPE VELOCITY | VELOCITY + trunc(127·A), clamped 0–127, fixed at note start: at VELOCITY 64, +32 → 127 and −32 → 1 (≈ −60.6 dBFS) | SQUARE, d = ±8, ±16, ±32 (A-F150; round 7's "no effect", A-F140, was the LFO at 0 at each note-on) |
| AMP ENVELOPE ATTACK | ≈ +2 ATTACK steps per DEPTH step (127·A), fixed at note start: ATTACK 32 at +16 = ATTACK 64, at −16 = ATTACK 0 | d = ±8, ±16, +32 (A-F147) |
| PLAYBACK LENGTH | LOOP ON, every block: the negative half moves the loop end by A × the loop body (E − LOOP START): −303 / −533 / −764 frames at DEPTH −16 on loop bodies 1,216 / 2,138 / 3,060. The positive half moves it by A × (sample end − E): +1,489 / +2,233 / +4,471 frames at DEPTH +1 / +2 / +4 with 74,572 frames to the end. Code: also at note start, negative A × (E − START), positive A × (sample end − E), clamped | A-F141, A-F154, A-F158 |
| PLAYBACK LOOP START | the loop shortens in **both** half-cycles (up to 303 frames at \|d\| = 16); +16 and −16 gave the same trace. The code moves it by \|A\| × (E − LOOP START), always later (`fabsf`) | A-F142, A-F156 |
| PLAYBACK START | read at note start; the whole window (start, end, loop points) shifts by A × (sample length − START) for positive A (fitted to 10 notes at three START settings, within 4 frames), by A × START toward the sample start for negative A (from the onset delay, within about 1 ms) | A-F143, A-F155 |
| AMP ENVELOPE HOLD | ≈ +2 HOLD steps per DEPTH step, fixed at note start: HOLD 32 at +16 = HOLD 64 | d = ±8, ±16, +32 (A-F148; A-F144's "no change" was a take on ATTACK, A-F146) |
| AMP ENVELOPE RELEASE | ≈ +2 RELEASE steps per DEPTH step, fixed at **note start** (a DEPTH change before the note-off is ignored) | d = ±16, +8, two mid-note changes (A-F149) |
| PLAYBACK PITCH | ±d × 3/8 semitone, so ±24 semitones at d = 64 | d = 2, 12, 63 (A-F118) |
| MIXER SEND AMOUNT | ±round(127·A) send steps, every block, clamped at 127: SEND 64 at +16 = 96, at +32 = 127 | d = ±8, ±16, +32, one mid-note change (A-F151) |
| FX1/FX2 parameter | + A × the parameter's full range (normalised), every block, clamped; then the effect's own conversion, stepped for some knobs (F232) | COMPRESSOR OUTPUT GAIN = round(50·x) whole dB: +3, +6, +12, +19, +25, +31 dB at DEPTH +4 … +40, and pass by pass over 7 s notes (F230, F231, F233); DELAY TIME 10 + 990·x ms in whole ms (measured about 1 % short at large A); LO-FI PREAMP level (1 + 0.2·10^(42x/20))/1.2 below the clip level, +2.85 dB at A = 0.25 (F234) |
| MIDI CC1/CC2 (MIDI tracks) | sent as MIDI on the track's out channel, every 11.6 ms while it changes, **only if that parameter's ACTIVE button is on** (MIDI CC page): CC value base + int(64·value), clamped 0–127; PITCH BEND base + int(8192·value), 14-bit; AFTER TOUCH base + int(64·value), 0–127 | CC1 PARAMETER 3 (CC #7), PITCH BEND (±8,191) and AFTER TOUCH (0–63) on track 16 (S-F072, S-F074); CC2 and PARAMETER 4–6 by code only |

- **Volume and pan scale (A-F153).** VOLUME moves round(127·A) steps (±2 × DEPTH, as measured) and PAN round(64·A):
  +32 → 0.51 × 64 = 32.6, measured ±32.5–32.6 (A-F152). That is why positive pan DEPTH looked one step wider.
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
- **MIDI CC1** and **MIDI CC2:** PARAMETER 1–6 (a MIDI track's CC1 and CC2 pages; on CC1, PARAMETER 1 is PITCH BEND and 2
  AFTER TOUCH; on track 16 the others were CC #7, #1, #2 and #10). They act only on MIDI tracks (S-F072).
- **MIXER:** VOLUME, PAN, SEND AMOUNT

Measured: MIXER VOLUME, PAN and SEND AMOUNT; PLAYBACK PITCH, LENGTH, LOOP START and START; all four AMP ENVELOPE
destinations; one FX parameter (COMPRESSOR OUTPUT GAIN, F230, F231); MIDI CC1 PARAMETER 1–3 on a MIDI track (S-F072,
S-F074). Not measured: the other FX parameters (their conversions are read from the code, F232), MIDI CC2, and CC1
PARAMETER 4–6. For the FX parameters see H068 in [open-questions.md](../open-questions.md#effects).

## In the code (emulated, loop-reviewed: A-F065–A-F074)

Reviewed by the worker/critic loop on 2026-12-16 in the emulator, against the real 1.60 `LfoProcessor`. Model
[tools/player/lfo.py](../../tools/player/lfo.py), check
[check_lfo.py](../../tools/player/verify/check_lfo.py) (constants read from your own 1.60 file at run time).

**When it runs (A-F065).** Once per block, inside the track's block processing, before the PlayerUnit of the same
track, so the value reaches that block's sound. It renders the block into its own buffer and sends one value per
block, which answers the update-rate question: **per block** (as the static reading A-F153 above also found).

**The value per block (A-F068).** For SINE and TRIANGLE (types 0, 1) the mean of the block's samples; for the other
shapes, and at any retrigger, the sample at the event's offset. Clamped to ±1. Sample & Hold keeps its value until a
FULL step.

**Speed (A-F068), the `speedRemap` question.**
- SYNC off: with i = SPEED (0…127), period = 62.5 + 15,937.5 × (i/127)² ms. So 0.0625 s at 0 and
  16.0 s at 127; the measured table above ends at 15.993 s. This is the same law as the static reading
  A-F153 above, here confirmed in emulation.
- SYNC on: period = (15,000 / BPM) × the sync entry, the 12 entries being 1/2, 1, 2, 3, 4, 8, 12, 16, 32, 48, 64 and
  128 sixteenths (as A-F124 found on the unit). Changing speed or sync keeps the oscillator's phase.

**Depth and phase (A-F068).** amp = round(DEPTH / 63, 2 decimals) for DEPTH ≥ 0 and round(DEPTH / 64, 2 decimals)
for DEPTH < 0. PHASE OFFSET o is a phase of o/100 of a cycle (SINE starts at +0.75). The shapes are the shared
oscillator's waveforms 0 SINE … 6 RANDOM, with no inversion or offset. The amplitude law is the same as the static
reading A-F153 above, here confirmed in emulation.

**Retrigger and modes (A-F066, A-F068).** In Trigger mode a FULL step (and a HALF step with Trigger On Full & Half)
restarts the LFO 44 samples after the step, the same 44 samples after which the voice starts, so the restart lands
on the note's sound (A-F123). Free mode keeps the phase; Sample & Hold takes a new value on those steps.

**Destinations (A-F067, A-F072).**

| Destination | Law in the code | Unit reading |
|---|---|---|
| Playback pitch | cents = trunc(x × 2400), added to the track pitch and clamped ±2400 every block | ±d × 3/8 semitone: 2400/63 ≈ 38 cents per DEPTH step |
| Player volume | trunc(x × 127), added to the volume index, clamped 0…127 at the Amplifier trigger (A-F060) | — |
| Mixer volume fader, pan, volume knob | round-half-away(x × k) added to the track value and clamped, after the LFO and before the PlayerUnit; k = 127 for volume, 64 for pan | ±2·d volume steps clamped at 127; ±d pan steps |
| START, LOOP START, LENGTH, ATTACK, HOLD, RELEASE | each sets its own PlayerUnit term (the others are zeroed every call) | — |
| Effects (dest 100–155, 200–255) | value added to the effect parameter, clamped 0…1 | — |
| MIDI | sent every 8th block for 13 destinations | — |

The pan row answers the unit's 64/63 question (the same account as A-F152/A-F153 above, confirmed in emulation). With k = 64, a positive DEPTH d swings 64 × round(d/63, 2) pan steps,
so +63 reaches ±64 and +32 reaches ±33 (0.51 × 64 = 32.64, rounded to 33), one step wider, as seen on the
unit; a negative DEPTH d swings exactly |d|.

**Lifecycle (A-F070, A-F071).** Transport start and a count-in restart the LFO at sample 0 of the next block (with COUNT IN, at bar 1, not at PLAY; on the unit A-F174); a
scene switch or scene edit re-reads the LFO settings there. Changing SHAPE while running converts the oscillator's
position to the new shape (RANDOM draws a new random offset at once). `processMono` is the LFO's only render path
(A-F073).

Bit-exact in emulation: 396 value cases (79,200 blocks), 168 shape changes, 20 lifecycle sequences, the player and
mixer destinations, with held-out sets fixed before the model ran. Not confirmed: which MIDI message each MIDI
destination sends.

## Open questions

- ~~The speed law in the code~~: answered above (A-F068).
- What made round 5's one Trigger take restart 0.15 s early (A-F115); it did not recur in 27 notes (A-F123).
- Trigger On with real HALF steps: **not testable on 1.60**, which never creates HALF steps (S-F041–S-F043).
- The destinations of Chorus, Flanger, Phaser, Distortion, 2 Band EQ, Multi Mode
  Filter and Ducker on the unit (their code conversions are in F232). Round 11 measured six of these effects'
  own knobs on the unit (F240–F246), but not under the LFO.
- LENGTH with v ≠ 0 at note-on, where the code also moves the end at note start (A-F158).
- Incoming MIDI Start / Continue under DIN sync and the LFO phase (A-F159, code only; S-F082 shows Start under DIN MIDI
  sync starts the transport, but the LFO was not recorded). The COUNT IN reset path is confirmed on the unit at 1 BAR
  (A-F174; 2 BAR not tried).
  Pause/resume keeps the phase on the unit (A-F173). Under INTERNAL sync, incoming Start / Continue did not start the
  transport, with or without clock (S-F080, S-F081).
- Pitch steps on the unit (the code gives trunc(x × 2400) cents). The 64/63 pan scale is answered above; the update
  rate is one value per 64-frame block in the code (A-F153; also answered above), not measured as such on the unit.
- Which MIDI message each MIDI destination sends (A-F072, static reading only).
