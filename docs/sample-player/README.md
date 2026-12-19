# Sample player in firmware 1.60

How the TORAIZ SP-16 application turns a sample into a voice: the per-track `PlayerUnit`, its time-stretch
manager and three stretch engines, the pitch and speed laws, and the resampling engine used when TIME STRETCH is
OFF. This page is the first part of a wider audio-engine study. It covers what is established so far and lists
what is still open, so treat it as work in progress.

**Scope: firmware 1.60 only.** Every address is a virtual address in the 1.60 `EP085_Main_R` (12,000,396 bytes,
SHA-256 `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`). Every address is
wrong for every other version. No firmware bytes, no disassembly and no decompiled listings are reproduced here.
Read [DISCLAIMER.md](../../DISCLAIMER.md) first.

**Review status.** The emulated results (A-F001–A-F008, the emulated part of A-F015, and A-F016–A-F018) were
reviewed by the worker/critic research loop on 2026-12-15/16, as the effects and sequencer pages were. For each
claim a worker re-derived it with its own run, and an independent critic re-ran it on held-out cases and checked
that planted errors were caught. Several imported readings were corrected or withdrawn, most visibly the "worker
thread" explanation of RESMPL and M.TMP (see [below](#resmpl-and-mtmp-a-f004-a-f017)). The unit results (A-F009–A-F014
and the unit part of A-F015) are physical-unit evidence from one SP-16 and one sample; the loop does not touch the
unit, so they were **not re-run** and keep their original labels. A third unit session (A-F101–A-F107, see
[Measured on a unit, round 3](#measured-on-a-unit-round-3-a-f101a-f107)) was checked once by an independent
reader against its analysis outputs, not by the loop. Rounds 4–6 (A-F108–A-F126) were checked the same way; rounds 7 (A-F140–A-F145), 8 (A-F146–A-F153), 9 (A-F154–A-F157) and 10 (A-F158–A-F159) were checked once the same way. The
track LFO has its own page: [lfo.md](lfo.md).

## How to use this page

- **Labels.** **confirmed** = shown in the code and checked (bit-exact in emulation, or read back from a running
  unit); **likely** = strong evidence, not proven; **guess** = plausible. Unlabelled statements are confirmed.
- **Finding IDs.** Claims carry `A-F0xx` IDs from the scrubbed ledger
  [research-notes/AE-sample-player/findings-ledger.md](../../research-notes/AE-sample-player/findings-ledger.md),
  which records the evidence. Open questions have `A-H0xx` IDs from
  [hypotheses.md](../../research-notes/AE-sample-player/hypotheses.md) (see also
  [open-questions.md](../open-questions.md#sample-player)). The `A-` prefix keeps them apart from the effects
  (`F`, `H`) and sequencer (`S-F`, `S-H`) IDs.
- **"Bit-exact"** means bit-exact to the real 1.60 routines run in emulation: the real `PlayerUnit` constructor,
  `prepareToPlay`, render, play-parameter manager (PPM) and time-stretch manager, in the published sequencer rig
  ([tools/seq/verify](../../tools/seq/verify/), `H011_voice_trigger.PlayerRig`) with a synthetic sample.
  "Unit" means read back from, or recorded on, a running SP-16 (read-only memory reads, settings restored).
- **Models and checks.** [tools/player/scratch_engine.py](../../tools/player/scratch_engine.py) is the OFF-mode
  engine as one persistent per-track object with the PlayerUnit side (flush-to-zero, carried state, ratio-1 snap,
  reverse); [scratch_persistent.py](../../tools/player/scratch_persistent.py) is an independent engine-only version
  used by the RESMPL check; [region_loop.py](../../tools/player/region_loop.py) adds start, end and loop; the
  `fgpr_*.py` files are the M.TMP engine. The scripts in [tools/player/verify/](../../tools/player/verify/) run them
  against the real routines. All read their constants from your own 1.60 file. See
  [tools/player/](../../tools/player/README.md).

## Status

| Area | State | IDs |
|---|---|---|
| Which engine each TIME STRETCH setting uses | confirmed (code, emulation and unit): OFF and RESMPL Scratch, M.TMP FGPR; Scan is built but never renders | A-F001, A-F002, A-F009, A-F019 |
| Pitch ratio law (cents → ratio) and range per mode | confirmed, bit-exact | A-F003, A-F011 |
| Speed in RESMPL / M.TMP | confirmed in emulation: one speed per block, tempo ÷ sample BPM (1.0 when the BPM is 0), clamped 0.25…4.0 (RESMPL) or 0.5…2.0 (M.TMP), negated for reverse; project tempo ÷ sample BPM end to end, with the sample BPM from the `.wav.dat` bars (or an estimate) at a fixed 44,100 Hz; on the unit `likely` project BPM ÷ sample BPM (one sample) | A-F002, A-F010, A-F020, A-F039–A-F041 |
| OFF-mode engine (resampling): position, interpolation, pitch-down filtering | confirmed, bit-exact for a fresh voice (with NEON flush-to-zero) | A-F005–A-F008 |
| OFF-mode engine on a real unit | likely: null test matches at +7 and −12 semitones | A-F013, A-F014 |
| State carried from one voice to the next | confirmed in emulation: one persistent object per track; fraction, gain and sections carry through trigger, stop and sample end; ratio-1 snap on the signed ratio; a pitch change during a voice is dropped | A-F015, A-F016, A-F018, A-F035–A-F038 |
| "TimeStretch is Not Ready" | confirmed: the sample reader has no source; that block is silent and the voice is held for one block | A-F032–A-F034 |
| RESMPL audio | confirmed, bit-exact in emulation (persistent Scratch model at the clamped tempo ratio, reverse included) | A-F020, A-F021 |
| M.TMP audio (FGPR engine) | confirmed, bit-exact in emulation from voice start: a time-domain splice stretcher plus a linear resampler (some paths not exercised, see below) | A-F022–A-F031 |
| Start, end and loop (OFF mode, forward) | confirmed in emulation, bit-exact: the region is start + length, clamped to the sample; the loop wraps from the exclusive end to loop start with the fraction carried and no crossfade; loops shorter than 128 frames are ignored; with loop off the voice stops near the end and the Amplifier is not touched. On a unit the loop wraps to LOOP START with no level change | A-F043–A-F047, A-F102 |
| Reverse (OFF mode) | confirmed in emulation, bit-exact: starts at the region end; its own loop end (start + end − loop start, the mirrored region) with its own 128-frame gate; wraps when the position goes below loop start; with the loop off it re-enters at the end below frame 0. On a unit reverse plays from the end and reads the reversed region to within 0.1 sample | A-F048–A-F052, A-F103, A-F119, A-F121, A-F122 |
| Loop in RESMPL / M.TMP, pitch change mid-voice, retrigger while a voice sounds | open | A-H007, A-H008 |
| Amp envelope | confirmed in emulation, bit-exact: curve 0 linear, any other curve a cubic in double precision; hold shares the attack's counter; index 127 = endless hold or a release that never decays; times from a closed-form table; volume is the last multiply. On a unit (`likely`) attack and release are linear and share their times, hold counts from note start, GATE note-off starts the release | A-F053–A-F057, A-F104, A-F105, A-F112 |
| Velocity and volume | confirmed in emulation: two separate gains. VELOCITY (CC 26, the note's velocity) is the voice's volume index, latched at each Amplifier trigger through the Amplifier law `0x3492f8`; lock 4 replaces it for one trigger on some trigger types; clamp(index + LFO, 0, 127). On a unit VELOCITY is taken at note start; a CC 26 change under a held note does nothing (A-F172, `likely`). Track VOLUME (CC 7) is the mixer fader after the voice: table `0x83e050`, (i/100)² for 10–100, fixed dB steps below 10, +6.02 dB at 127, with a 100-sample ramp. Both match the unit measurements within 0.05 dB (A-F086; the unit's own fits, A-F170, A-F171); A-F106 is resolved (it had been compared with the wrong table) | A-F058–A-F061, A-F084–A-F088, A-F106, A-F170–A-F172 |
| Glide | refuted: no glide reaches a sample track in OFF mode; CC 5 / CC 65 and the Glide box belong to the MIDI-CC list and the filter effect | A-F062–A-F064 |
| Track LFO | confirmed in emulation, bit-exact ([lfo.md](lfo.md#in-the-code-emulated-loop-reviewed-a-f065a-f074)): once per block before the PlayerUnit; block value; speed, sync, depth and phase laws; every destination's law; lifecycle. Agrees with the unit readings (period law, 12-entry SYNC list, depth per destination). On a unit also: envelope destinations ≈ 2 steps per DEPTH step fixed at note start, SEND per block, PHASE OFFSET start phase, and the code's exact speed law; LENGTH by A × the loop body and START by A × (sample length − START) | A-F065–A-F074, A-F108–A-F110, A-F112, A-F114–A-F118, A-F120, A-F123–A-F126, A-F146–A-F159, A-F173, A-F174 |
| Choke groups | confirmed in emulation: groups 0…7 (−1 = none, the default); in a block, the lowest-numbered triggering track of a group wins and every other track of that group gets the 44-sample close from frame 0 of the block | A-F075–A-F078 |
| Sample decoding | confirmed in emulation: .wav and .aif/.aiff PCM, 16 or 24 bit, mono or stereo, 44.1 kHz only (other rates are refused at load, not resampled); x = int × 2^−(n−1), mono copied to both channels; at most 64.0 s per sample and a shared 256 MiB pool | A-F079–A-F083 |
| Scene change on the voice | confirmed in emulation (PlayerUnit output): no crossfade. The sounding voice gets the 44-sample Amplifier close from the scene offset; at offset + 44 the track switches to the new scene with the voice off, and a trigger pending in that block starts there. Agrees with the unit (a scene switch cuts the voice, A-F111, A-F113). The track itself ramps the new scene's volume, pan and send over 100 samples from the same offset (A-F095) | A-F089–A-F095, A-F107, A-F111, A-F113 |
| Track chain after the voice | confirmed in emulation, bit-exact from voice to track outputs: on a scene change the track's fader, pan and send ramp linearly over 100 samples from the scene offset where they changed; mute is after the voice with a 128-sample fade, and the muted voice keeps running | A-F094–A-F098 |
| Double step 0 (pre-echo) | confirmed in emulation: the early copy at a pattern-switch wrap is the double step 0 in the PlayerUnit; it starts at o + 44 and leads the main voice by exactly 64 − o samples for any sample, pitch or velocity (none for o ≥ 20) | A-F099–A-F100, S-F047, S-F063, S-F065 |
| Retrigger and MIDI notes | confirmed in emulation: pad hits, MIDI notes and sequenced steps share one trigger path (a FULL step); every retrigger is the 44-sample close from the offset with the new voice at +44, at any pitch (unit: 44.4 ± 1.3, S-F061). Note → pitch per stretch mode (below) | A-F201–A-F204, S-F059, S-F061 |
| Voice allocation | confirmed in emulation: 16 sample tracks, one PlayerUnit each, built at start-up: polyphony 1 per track, no shared voice pool, cap or stealing across tracks (only choke). A trigger during a running close ignores its offset and drops the pending voice | A-F205–A-F209 |
| CPU cost of a voice per stretch mode | measured on a unit for one retriggered sample: OFF ≈ 100 k, RESMPL ≈ 102 k, M.TMP ≈ 85 k cycles per 64-frame block | A-F101 |

## Overview

One `PlayerUnit` per track (ctor `0x162f10`, vtable `0x84a788`, 0x1f0 bytes, render `0x167c00`) holds one voice,
one `Amplifier` (envelope) and one time-stretch manager at `+0xfc`. The sequencer finding S-F049 gives the trigger
path; S-F050 gives the onset (frame 64·b + o + 44 after a FULL step).

### Fields read on the unit and in emulation (A-F002, A-F009)

| Offset | Meaning |
|---|---|
| `+0xb8` | stretch mode: 0 = OFF, 1 = RESMPL, 2 = M.TMP (3 on tracks with no sample) |
| `+0xc0`, `+0xc4` | pitch in cents (+0xc4 after the mode's range law) |
| `+0xc8` | pitch ratio (float; 999.0 on tracks with no sample) |
| `+0xcc` | speed (float) |
| `+0x96` | reverse flag: negates what is pushed to the engine (the ratio in OFF, the speed in RESMPL; in M.TMP only the speed) |
| `+0xfc` | time-stretch manager |

The stretch setter is `0x165210` (this, mode, cents, speed), the body of the task
`AsyncTaskWithArgs<PlayerUnit, tuple<enum_TimeStretchMode, int, float>>`. It writes the fields above, then tells
the manager whether to use the FGPR engine (`0x1680a8` → manager `+0x1c`). Three details matter for anyone driving
it (A-F002, A-F015):

- **A call that keeps the same mode does nothing**: `0x164ca4` returns early when the mode is unchanged, so the
  pitch, ratio and speed fields keep their old values.
- **A call while a voice sounds is parked** (`+0x1e0` = 1). The new-voice path applies it at the next trigger: it
  sets `+0xb8` to 3 first, so the same-mode early-out is passed and the new pitch takes effect from the voice's
  first frame.
- **In RESMPL and M.TMP the setter's speed is overridden every block.** The per-block routine `0x167350` recomputes
  speed = tempo ÷ the sample's BPM (1.0 when the sample has none) and passes it on.

### The time-stretch manager (A-F001)

The manager (ctor `0xdeb68`, 0xa8 bytes) is built for every track, and builds all three engines whatever the mode:

| Manager offset | Object | Notes |
|---|---|---|
| `+4` | `TimeStretchFGPR` (vt `0x83b6f0`) | a 0x50c48-byte state block (about 323 KB) per track |
| `+8` | `TimeStretchScratch` (vt `0x83bb10`, ctor `0xe0554`) | the OFF-mode engine |
| `+0xc` | `TimeStretchScan` (vt `0x83baa8`) | |
| `+0x10` | the current engine | Scratch after construction |
| `+0x18`, `+0x1c` | active engine index, requested selector (1 = FGPR) | both 0 at construction |
| `+0x24`, `+0x28` | 1.0 at construction | |
| `+0x2c`, `+0x30` | two small sub-objects (0x28 bytes built by `0xddb48`, 0x1c bytes built by `0xddf30`) | role not established (`likely`, critic note) |
| `+0x38`, `+0x68` | **two stereo gain ramps**, named `TimeStretchManagerMT` and `TimeStretchManagerScratch` | built by `0xdd9a8`: 3 ms = 132 samples at 44.1 kHz, start 1.0 |

The FGPR state block (0x50c48 bytes, about 323 KB) is allocated in the manager ctor (`0xdec2c`–`0xdec3c`) and
built in place by `0xdc034`. So 16 tracks hold about 5 MB of FGPR buffers even if no track uses M.TMP.

The two named objects are **not** worker threads (an earlier reading, withdrawn). The manager render `0xdf20c`
multiplies the FGPR output by the `+0x38` ramp and the Scratch output by the `+0x68` ramp, and its helpers
(`0xddb04` step, `0xddb3c` done, `0xdda84` set target, `0xdda60` set now, `0xddaf4` current value) only move those
ramps: a **3 ms crossfade** between the FGPR and Scratch engines.

**Pitch routing.** `0xdf098` always passes the ratio to the FGPR (vt+0x30, `0xdba20`, A-F017), and then to all three
engines (`0xde328` on `+4`, `+8`, `+0xc`) **only while `+0x1c` = 0**. In M.TMP the pitch therefore reaches only the
FGPR. `0xde328` clamps the rate to ±8.

### What each TIME STRETCH setting does (A-F002, A-F009, A-F010)

| Screen | `+0xb8` | Engine | Cents range law | Speed |
|---|---|---|---|---|
| OFF | 0 | Scratch: pitch by resampling, so pitch also changes length | clamp to ±2400 | forced to 1.0 |
| RESMPL | 1 | Scratch (selector 0); **only the speed is pushed to the engine, never the pitch** | octave fold: if \|c\| > 1200, move 1200 towards 0; no clamp | clamp 0.25…4.0, then replaced every block by tempo ÷ sample BPM; on the unit = project BPM ÷ sample BPM; PITCH is greyed out |
| M.TMP | 2 | FGPR ("master tempo", our reading of M.TMP, backed by the `MasterTempoQualityManager` name in F137: pitch independent of speed); the ratio goes to the FGPR only | octave fold, then clamp ±1200 | clamp 0.5…2.0, then replaced every block as in RESMPL |

The engine that renders was shown by code hooks in emulation (A-F002): OFF and RESMPL run the Scratch render
(`0xe1374` → `0xe0d10`), M.TMP the FGPR render (`0xdd224`). **The Scan engine is built but never renders in 1.60**
(A-F019). It would become the current engine only if the requested selector (`+0x1c`) were 2, and the only code
that writes the selector (`0xdfb6c`, called from `0x1680b8`) passes 0 or 1. The Scan vtable is referenced only in
the manager ctor. In emulation, across all three modes, reverse and mode switches, the only Scan routine that runs
is its rate setter (`0xe01cc`); forcing the selector to 2 does switch rendering to Scan, so the hooks were live.

The screen labels and the mode values were read together on a unit (the encoder does not wrap). The speed law
(project BPM ÷ sample BPM) is `likely`: one sample at one tempo (0.7455 = 120 ÷ 160.96, where 160.96 is the
tempo implied by the sample's info file, a quarter bar). In mode 1 the fold has no clamp, so cents of +2500 or
more, or −2401 or less, would index past the pitch tables and read neighbouring memory. Whether the UI can reach
that is open (`likely` not).

### Pitch ratio law (A-F003, A-F011)

ratio = float32(SEMI[⌊c / 100⌋ + 24] × CENT[c mod 100]), floor division, where SEMI is 49 floats at `0x84a2d8`
(equal to float32(2^((i − 24) / 12))) and CENT is 100 floats at `0x84a3a0` (equal to float32(2^(i / 1200)),
except entry 2, which is 1 ulp off). Not `pow()`, and not truncating division. Bit-exact against the real setter:
8,492 of 8,492 in the review's worker run (every cent from −2600 to +2600 in mode 0, steps of 7 plus 600 random
held-out values in modes 1 and 2) and 6,538 of 6,538 in the critic's own grid (steps of 11, offset 3). Planted
one-entry errors in either table are caught. In mode 1, folded cents of −2401 or less, or +2500 or more, read the
words next to the tables (for example a ratio of 0.0): emulated only.

On the unit, the on-screen PITCH maps linearly to cents (0.1 on screen = 10 cents), and the PlayerUnit's pitch
fields change only when a note is triggered: turning PITCH alone leaves them unchanged until the next hit.

## The OFF-mode engine: TimeStretchScratch (A-F005–A-F008)

This is the engine used with TIME STRETCH OFF, which is the default for one-shot drums. It is reconstructed
bit-exact for a fresh voice at a constant pitch, forward play
([scratch_engine.py](../../tools/player/scratch_engine.py)). Per output frame:

1. **Read position (A-F008).** A float32 fractional accumulator: f = f32(f + ratio), n = ⌊f⌋, I += n,
   f = f32(f − n). The first frame is at I + f = ratio, so at pitch 0 the voice starts at sample 1, matching S-F050.
   A double-precision accumulator does not match.
   The fraction lives at engine `+0x50`, the per-frame tables at `+0x58` (integer) and `+0x54` (fraction).
2. **2× half-band grid.** The engine builds a grid at twice the sample rate: even points are x[j] × 0.5, odd points
   are a 23-tap symmetric half-band FIR (11 coefficient pairs plus a centre of 0.5) between x[j] and x[j + 1]. The
   Scratch ctor copies the coefficients from `0xe0880` into a per-object table.
3. **4-point cubic on that grid**, with t = 2f on points 2I − 1…2I + 2 when f < 0.5, and t = 2f − 1 on points
   2I…2I + 3 when f ≥ 0.5. The cubic's constants (2, 1/6, 1/2) are built by the static initialiser `0x12cd0`.
4. **Gain and tone sections.** For ratio ≥ 1 the gain G is 2.0 and two first-order sections pass the signal
   unchanged (apart from float rounding, which matters for bit-exactness). **For ratio < 1 (pitch down) the engine
   darkens and lowers the sound.** G drops (T(r) = 18.165·r²·(1 − 2r) below r = 0.28348485, which is −2182.39
   cents, otherwise r·(r² + 3(1 − r)); smoothed by g = T + (T − G/2)·0.0625, clamped to [0, 1], G = 2g, so at
   −12 semitones the level drops to about 0.867). Both sections become first-order **recursive** low-pass sections
   (v = x − b·s, out = c·v + d·s, state clamped to ±2; b = 2r − 1, c = d = r). Only at exactly −12 semitones
   (b = 0) does a section reduce to the FIR [¼, ½, ¼]; at other pitch-down ratios the response is asymmetric and long
   (an impulse at −7 semitones lasts 110 frames). **Below
   ratio 0.5** (more than an octave down) a third high-pass-type section is added (b = −(0.9926 + 0.0148·r),
   c = (1 − b)/2, d = −c; coefficient routine `0xe0458`). Coefficients are recomputed only when the ratio changes
   by more than about 1.2e-7 (`0xe1104`).

Consequences a reimplementer would miss:

- **Flush-to-zero.** The 1.60 code runs these steps on NEON, which flushes denormal floats to zero. A model must do
  the same to be bit-exact on quiet or decaying signals (impulses, sine tails); the white-noise check never hits
  it. Both [scratch_engine.py](../../tools/player/scratch_engine.py) (since 2026-12-16; the earlier
  fresh-voice version did not) and [scratch_persistent.py](../../tools/player/scratch_persistent.py) flush.
- **No anti-alias filtering when pitching up.** Above ratio 1 only the half-band grid shapes the signal. At whole
  octaves up (ratio 2, 4) the engine is plain decimation: an impulse on an even sample stays a single frame, and an
  impulse on an odd sample is dropped entirely. A 15 kHz sine at +12 semitones comes out at 14,104 Hz, only 0.88 dB
  down.
- **Pitching down is not neutral**: it is filtered and quieter, by a fixed law of the ratio.
- **The engine reads ahead.** At −12 semitones an impulse's response is symmetric over 45 frames and starts 22
  frames before the impulse's nominal position.

**Validation (emulation, reviewed).** In the review, the worker's model (with flush-to-zero) matched the real render
`0xe0d10` on 212,976 of 212,976 frames (3 signals, 34 pitches, 21 of them held out) and the critic's re-run on
322,400 of 322,400 (4 new signals, 31 new pitches). Linear interpolation, a cubic without the grid, a fixed gain,
no third section, double-precision sections or position, and no flush-to-zero all fail; planted 1-ulp constant
errors, a swapped `t` branch, and missing smoothing, threshold or clamp are all caught. `check_scratch.py` re-runs
the white-noise check with the published model file (27 pitches in `--quick`, 79 in a full run, including
−2182/−2183 cents on either side of the gain-law knee).

**Validation (unit, A-F013, A-F014).** One unit, one 44.1 kHz 24-bit mono snare sample, TIME STRETCH OFF, takes
at pitch 0 (twice), +7, +12 and −12 semitones recorded from output 1 into an audio interface. Each take was
null-tested against the model after one calibration on the pitch-0 take (DAC clock about 66 ppm fast against the
interface, sub-sample start offset, about 10 Hz AC coupling, a 128-tap FIR for the analogue path) and one gain and
offset per take. Residual energy against the recording (the floor, pitch-0 take against pitch-0 take, is
−46.8 dB):

| Take | this model | linear interpolation | this model without the pitch-down stage |
|---|---|---|---|
| +7 | **−42.5 dB** | −33.7 dB | −42.5 dB (same above ratio 1) |
| +12 | −30.5 dB; **−43.2 dB** with the start a third of a sample in (A-F015)¹ | −30.5 dB | −30.5 dB |
| −12 | **−32.0 dB, gain 0.996** | −31.1 dB, gain 0.864 | −30.8 dB, gain 0.858 |

¹ First a one-parameter fit to the +12 take alone. On 2026-12-17 the start fraction was **predicted** instead, from
the +7 voice that played before it on the unit: 0.3308 in emulation
([check_p12_carry.py](../../tools/player/verify/check_p12_carry.py)), which nulls the take to **−43.6 dB**, as well
as the best fit. This holds for a +7 hit dispatched at offset 0 in its 64-frame block (F195, the offset of a pad hit
while stopped); other offsets give 0.32–0.43 or 0.82–0.92, and the odd ones fit worse than 0. ⅓ was known beforehand,
so this is a consistency check, not a blind prediction. The other two columns were not refitted with it. Details:
[ledger, 2026-12-17 desk check](../../research-notes/AE-sample-player/findings-ledger.md#2026-12-17-desk-check-the-12-start-fraction-predicted-from-the-7-take-emulation-not-loop-reviewed).

At −12 the model needs no gain correction while both alternatives need 0.86, which is the model's own pitch-down
level drop: `likely` support for the gain law. Above about 10 kHz at −12 neither variant matches; the energy there
is low. The residuals are far above the −60 dB target in A-H015, so this is support, not proof.

### State carried between voices (A-F015, A-F016, A-F018)

The engine is one object per track, and a new voice does not reset it. **The read fraction carries over from the
track's previous voice** (A-F015). In emulation, 36 of 36 carried fractions were predicted bit-exact from the
previous voice's ratio and length, and a model that resets the fraction fails every non-zero case; after voices at
whole-octave ratios the fraction stays 0.0. The only writers of the fraction (`+0x50`) are the Scratch ctor and the
per-frame routine `0xde7bc`. So two hits of the same pad at the same pitch can differ in sub-sample phase depending
on what the track played before; at octave ratios this changes which samples are kept, which is audible as
brightness. On the unit, the +12 take fits only if the voice starts about ⅓ of a sample in (unit evidence, not
re-run), and that fraction, 0.3308, is what emulation predicts from the +7 voice that played before it (footnote ¹
above).

The gain `G` (`+0x80`), the last ratio (`+0x4c`) and the tone-section states carry over too. Only the integer read
position is reset at the trigger (A-F016, A-F018). Two cases used to look like a glide from the previous pitch:

- **Pitch 0 after another pitch: the ratio-1 snap (A-F018).** At ratio 1 (|ratio − 1| ≤ 2^−23), a carried fraction
  f ≠ 1 is pulled towards 1 by f ← f − (f − 1)·0.0625 per frame while f > 1.0001, then set to 1.0. So a carried
  fraction decays by 15/16 per frame into the new voice (`0xde904`–`0xde954`). The new pitch itself is applied from
  frame 0; it is not a ratio glide.
- **−12 after −7 semitones:** the gain `G` carries (1.9218) instead of starting at 2.0.

A model that keeps the fraction, `G`, `+0x4c` and the section states across voices, resets the integer position at
the trigger and includes the snap is bit-exact: 39,552 of 39,552 frames over 16 voice pairs, and 57,880 of 57,880 in
the critic's 7 random 4-voice sequences. Scope: the rig's trigger path, constant pitch per voice, forward play.
This persistent model is published as [tools/player/scratch_persistent.py](../../tools/player/scratch_persistent.py);
[check_resmpl.py](../../tools/player/verify/check_resmpl.py) runs it on 16 voice pairs (115,328 of 115,328 engine
samples, both channels, bit-exact on 2026-12-16). `check_scratch.py` checks the same object as `scratch_engine.Track` over 26 random
voice sequences (315,280 of 315,280 samples bit-exact on 2026-12-16). Its `carry` report scores a fresh-state engine
that takes only the carried fraction: 17,963 of 19,776 frames over 16 pairs; the rest is the snap and the carried
gain.

**Reviewed further (A-H016, 2026-12-16; A-F035–A-F038, emulated and static).**

- **One persistent object (A-F035).** A model that keeps the fraction, `G`, `+0x4c` and the section states for the
  whole life of the track, resets the integer position at the trigger, and includes flush-to-zero and reverse is
  bit-exact on random sequences of 2–6 voices from −2400 to +2400 cents, reverse included: 821,072 of 821,072 frames
  over 50 sequences, 305,440 of 305,440 on 20 held-out sequences, and 315,280 of 315,280 in the critic's own run.
  Fresh state per voice, sections reset at the trigger, and no flush-to-zero all fail.
- **The snap tests the signed ratio (A-F035, revises A-F018).** The test at `0xde900` reloads the signed rate, so a
  reverse voice at ratio −1 is never snapped. A model that tests |ratio| fails.
  [scratch_persistent.py](../../tools/player/scratch_persistent.py) did that until 2026-12-16 and now uses the signed
  ratio; `check_resmpl.py` gained voice pairs that switch direction into speed 1.0, which the |ratio| version fails.
- **A pitch change during a voice is dropped (A-F036).** The setter `0x165210`, called while a voice sounds, parks
  the request; each block `0x1673e4` tests it and calls `0x164ca4`, which returns early when the mode is unchanged
  and never writes the cents. The request reaches neither this voice nor the next. With no voice sounding, a call
  that keeps the mode also leaves the pitch unchanged: on this path only a mode change applies new cents. Scope: the
  direct setter path; the per-voice pitch path (`+0x170` → `0x1648d4`) was not covered.
- **Stop and sample end leave the state carried (A-F037).** `0x16392c` (stop) writes only `+0x1a4`/`+0x1ac`; with the
  rig's envelope the voice keeps sounding, so for the engine a stop changes nothing. Past the sample end, forward,
  1.60 keeps reading; the zeros come from the rig's reader stand-in, so the real reader's behaviour there is not
  established. Reverse below frame 0 gets zero gain from 1.60 code (`0xe10d8`). A stop through a real release
  envelope was not run.
- **What survives what (A-F038).** Trigger, a setter call mid-voice, stop, sample end and OFF → RESMPL → OFF all keep
  the fraction, `G`, `+0x4c` and the section states. Setting a new source (`0xdef00`, which also restarts the read
  position) and switching back from M.TMP zero the section states. OFF → M.TMP → OFF is static-only: the Scratch
  engine keeps rendering for about 3 blocks after the switch, which is not modelled.

## Start, end and loop (A-F043–A-F047)

Reviewed by the worker/critic loop on 2026-12-16, OFF mode (Scratch engine), forward play only. Loops in RESMPL and
M.TMP and loops in reverse are not covered here (A-H008).

**The region fields (A-F043, static).** `PlaybackData` holds start (`+0x24`), loop start (`+0x28`), **length**
(`+0x2c`, not an end point) and loop on/off (`+0x30`), all in whole frames. The voice-parameter routine `0x15edec`
(called from the PPM apply `0x15f5cc` inside the PlayerUnit render) turns them into the PlayerUnit's pending fields:

| PlayerUnit | Value |
|---|---|
| `+0x158` | start′ = max(start, 0) |
| `+0x15c` | end = min(**raw** start + length, sample length), signed |
| `+0x164` | loop start, as stored |
| `+0x160`, `+0x95` | loop flag |

Voice start (`0x166948`) is the only reader of the pending fields and copies them into the voice. So a region change
reaches the next voice, not the one playing. Parameter locks and LFO offsets on these fields are read by the same
code but were not run. The loop-sync offset `PU+0x180` (`0x165b20`) was seen but not modelled.

**The loop (A-F044).** The loop setup `0x166b04` runs at voice start and every block. It passes
lo = max(loop start, 0) and hi = end to the engine.
- A loop shorter than 128 frames (end − loop start < 128, including loop start ≥ end) is **disabled in the engine**,
  while the PlayerUnit's loop flag stays on. Such a voice never stops and reads on past the sample.
- The wrap is in `0xde7bc`: when the integer read position reaches hi it is set to lo. The end is **exclusive** and the
  read fraction carries across the wrap.
- There is **no crossfade**. The engine's declick flag is set only by its constructor and by one routine that nothing
  calls.

The model matches 1.60 bit-exact at the PlayerUnit output in emulation: 80 build cases (495,616 samples), 26 held-out
cases, 10 through the real reader path and 8 new critic cases (27,392 samples). Wrapping to the start instead of the
loop start, resetting the fraction, an inclusive end, an 8-frame fade and an end off by one all fail.

**Split blocks (A-F045).** If a wrap falls inside a block (other than the block where the voice starts), `0x167350`
renders that block in two engine calls, split at the wrap. In the render routine `0xe0d10` position and rate are
indexed by the frame plus the call's cursor, but the read fraction by the frame alone. So the frames after the split
use the fractions of the block's first frames. At pitch 0 this changes nothing; at other pitches a model without this
quirk fails 25 of 80 cases.

**Loop off: the end (A-F046).**
- `0x1664a0` zeroes the output only after the **last frame whose read position equals the end exactly**. If no frame
  lands exactly on the end, nothing is zeroed and the frames past the end are played. With start 5000, length 3
  and +700 cents, 18 of 20 frames past the end were non-zero.
- `0x1677c4` then clears the sounding flag (`PU+0x94`), and render skips the voice from the next block.
- The Amplifier is not closed, released or retriggered on this path.
- Past the sample length the real read path (`0xbfa28` → `0xbfbe8` → `0xbc290`) returns zeros. This closes the open
  item of A-F037 for loop off.
- A retrigger after the end is bit-exact (5 of 5), with fraction, gain and section states carried (A-F037, A-F038).

Caveats: in the rig the output buffer is cleared before each block; what the real caller leaves in blocks the voice
does not write is not established. The envelope is a stand-in (attack 0, release 0).

On a unit (A-F102) the loop wraps at the sample end to LOOP START with no level change, which agrees with this.

**Model (A-F047, A-F052).** [region_loop.py](../../tools/player/region_loop.py), checked by
[check_region_loop.py](../../tools/player/verify/check_region_loop.py) against the real 1.60 PlayerUnit at run time:
151 cases (74 forward, 77 reverse), 958,848 of 958,848 samples bit-exact on 2026-12-16; an end off by one, a
reverse bound off by one and five alternative explanations fail. Its known blind spots: a voice stopped at
position < start instead of ≤ start, and a toggle that does not disable the loop. It builds on
[scratch_engine.py](../../tools/player/scratch_engine.py), which is now the loop's persistent model.

### Reverse (A-F048–A-F052)

Reviewed by the loop on 2026-12-16, OFF mode, with the same rig and checks as above.

- **First frame (A-F048).** The reverse flag (`PlaybackData +0x31`) reaches the PlayerUnit through `0x165a2c`
  (pending `+0x16c`, live `+0x96`); voice start copies it. A reverse voice starts at the region end: at pitch 0 the
  first output frame is x(end), where a forward voice starts with x(start + 1), so both directions cover frames
  start + 1 … end. The loop-sync offset `+0x180` is dropped in reverse.
- **Reverse loop (A-F049).** Without a loop-start parameter lock, `0x15edec` sets a reverse loop end
  `PU+0x168` = max(min(raw start + end − loop start, sample length), 128): the loop region mirrored inside the
  region, which agrees with the unit's screen (A-F119). The reverse branch of the loop setup has its **own gate**:
  the loop is disabled when `+0x168` − start < 128, not when the forward span is short. For example start 0, loop
  start 950, length 1000 is disabled forward but a 128-frame loop in reverse. The wrap is exclusive: when the
  position goes below lo it becomes hi − 1; the fraction carries, there is no crossfade, and the split-block quirk
  (A-F045) applies.
- **End and re-entry (A-F050).** With the loop off the output is zeroed after the last frame exactly on the start,
  and the voice stops when the new position ≤ start. If the position goes below frame 0, the next block's position
  is position + end, so a reverse voice whose loop is disabled re-enters at the region end.
- **Lifecycle (A-F051).** A retrigger after the earlier voice has ended, mixing directions, carries the engine state
  as in A-F037/A-F038. Toggling reverse during a looped voice disables the loop for that block; the position
  carries. **Not modelled:** a retrigger while the earlier voice still sounds.

Bit-exact: worker 85 build cases (505,088 samples) and 14 held-out, critic 61 of 64 fresh cases plus 11 targeted
(the 3 misses are the retrigger-while-sounding case). On a unit, reverse reads the reversed region to within 0.1
sample (A-F121).

## Amp envelope, volume and glide (A-F053–A-F064)

Reviewed by the worker/critic loop on 2026-12-16, OFF mode, one voice in the rig. Models:
[envelope.py](../../tools/player/envelope.py), [volume.py](../../tools/player/volume.py) and
[glide.py](../../tools/player/glide.py), each with a check in [tools/player/verify/](../../tools/player/verify/)
that recomputes from your own 1.60 file.

### The envelope (A-F053–A-F057)

**Order (A-F053).** The PlayerUnit renders the voice, then runs the Amplifier on the same buffer: a pending trigger
sets attack, hold and release from their indices and the volume input, then the stage routine dispatches attack,
hold, release or close. The volume is latched at the trigger and is the **last** multiply in every stage. The
Amplifier factor 0.76454 seen earlier (A-F005, A-F008) is simply the volume law at index 100.

**Curves (A-F054).** The curve setting is stored as given; the render tests only `== 0`. So 0 is linear and every
other value is the curve.
- Attack: d += 1/N per frame in double; gain = f32(d) if linear, else f32(1 − e³) with e = 1 − d.
- Release: d −= 1/R per frame in double; gain = f32(d) if linear, else f32(d³); output ((x × g) × c0) × volume, where c0
  is the gain reached at the end of the attack.

A cube in float32, a dB-linear law, a square law and a float32 accumulator all fail. A curve change during a stage
forces that stage linear until the next trigger (static only).

**Hold (A-F055).** The hold counter starts at the trigger and counts attack frames too, so attack plus hold last
max(N − 1, H − 1) frames from the start; the unit reading "hold counts from note start" (A-F112) agrees. Hold index
127 never ends; release index 127 holds the level reached forever. Knob position → index is round-half-even of
norm × 127.

**Times (A-F056).** One table of 128 floats each for attack and for hold/release, in eighths of a second,
piecewise linear (attack breakpoints at indices 0, 20, 30, 60, 92, 98, 111; hold/release at 0, 20, 30, 60, 92, 96,
110, 126). Steps = rint(f32(T × 5512.5)); attack N = steps + 1, hold H = steps + 1, release R = max(steps, 44). So
attack index 1 is 277 samples (≈ 6.3 ms) and index 64 is 49,613 (≈ 1.13 s); release index 126 is 352,800
samples (8.0 s). [envelope_tables.py](../../tools/player/envelope_tables.py) prints every index from your own file.

Bit-exact: 51 cases (3,490,560 frames; 12 held-out, hashed before the model was run), critic 12 of 12 fresh cases.

### Velocity and volume (A-F058–A-F061)

- **"Velocity" is the volume index (A-F058).** `setVelocity_PUnit` writes the same field (`PU+0x19c`) as the volume
  setter; there is no second velocity gain. The `bVelocityEffective` flag is copied to a field nothing reads.
- **Lock 4 (A-F059)** replaces the track volume (it does not scale it) for one trigger, but only on trigger types
  with bit 2 set, or bit 0 with retrigger mode on; other types keep the previous value.
- **Volume input (A-F060)** = clamp(volume index + LFO term, 0, 127), the LFO term being trunc(x × 127) limited to
  ±127. It is latched at the Amplifier trigger, so a change during a voice is heard from the next trigger.
- **Volume law (A-F056).** 0 → 0.0; then linear segments over 1–8, 9–14, 15–19 and 20–126; 127 and above → 1.0.
  Index 64 gives 0.4506, 100 gives 0.76454.

Bit-exact on 78 cases (6 held-out), with 4 alternative laws failing.

**This law is VELOCITY, not track VOLUME.** The volume index above is the note's velocity (CC 26). Track VOLUME
(CC 7) is a different gain in the mixer; see the next section. Earlier notes compared the unit's VOLUME step (A-F106)
with this law (−9.46 dB for 50 → 25) and called it a mismatch; that used the wrong table.

### Track VOLUME and VELOCITY (A-F084–A-F088)

Reviewed by the loop on 2026-12-17, with the owner's unit measurements as the reference. Model
[volume_cc.py](../../tools/player/volume_cc.py), check
[check_volume_cc.py](../../tools/player/verify/check_volume_cc.py).

- **Incoming CCs (A-F084).** A MIDI-in CC is dispatched through a 36-entry table: the 35 CCs already mapped plus CC 3.
  CC 7 and CC 26 have separate handlers. (The routine at `0x14c3f8`, earlier taken for the CC consumer, is a MIDI
  output routine.)
- **VOLUME, CC 7 (A-F085, A-F087).** Sets the track's mixer fader. The gain is a 128-entry table indexed by the value:
  0 silent; 1–9 fixed steps (−54, −50, −48, −46, −45, −44, −43, −42, −41 dB re 100); (i/100)² for 10–100; above 100
  rising to 2.0 (+6.02 dB) at 127. It is applied at the end of the track's block, after the sample player, and a
  change ramps linearly over 100 samples. It is the same fader the effects study found (F096).
- **VELOCITY, CC 26 (A-F085).** Sets the scene's Amplifier volume index, used at the next trigger through the law
  above (A-F056, A-F060). VOLUME (live, ramped) × VELOCITY (latched per note) is a plain product.
- **Against the unit (A-F086).** Every measured ratio matches within 0.05 dB, for example VOLUME 127 vs 50
  +18.06 dB (unit +18.02), VOLUME 50 → 25 −12.04 dB (unit −12.0, A-F106), VELOCITY 50 vs 127 −9.67 dB. With the
  two tables swapped 14 of 15 ratios fail.
- Not traced: how the panel's VOLUME knob reaches the same fader (the MIDI CC was used).

### Glide: none on a sample track (A-F062–A-F064)

A-H011 is **refuted**.
- The CC 5 and CC 65 names exist only in the MIDI-CC name list used by the MIDI-track CC picker. The MIDI-in CC
  dispatch has no entry for CC 5, and sends CC 65 to an effect parameter.
- The Glide box on screen sits with the filter effect's Gain and Resonance boxes.
- Every writer of the PlayerUnit's pitch fields sets the final value at once.
- The engine's ratio smoother (`0xde63c`, step (target − current)/512) is never engaged in OFF mode, because the
  rate push always passes flag 1. In emulation 18 trigger sequences are bit-exact to the no-glide model; forcing
  flag 0 makes the smoother run and the output differ, as a control.

Not traced: sequencer-side producers of successive pitch locks; M.TMP static only.

### Choke groups (A-F075–A-F078)

Reviewed by the loop on 2026-12-16, OFF mode, pitch 0. Model [choke.py](../../tools/player/choke.py), check
[check_choke.py](../../tools/player/verify/check_choke.py).

- **Setting (A-F075).** The choke group is stored per track, −1 = none (the default), 0…7 a group (the screen shows
  0…8, value − 1). The setter clamps to −1…7.
- **Who chokes whom.** Once per block the Sequencer collects the tracks with a FULL step in that block (muted
  tracks and group −1 skipped). In each group with a trigger, the lowest-numbered triggering track wins; the other
  triggering tracks of that group in the same block get no new voice, and every other track of the group is
  stopped, muted ones included. A track never chokes itself.
- **What it sounds like (A-F076).** The stopped voice gets the same 44-sample close as a retrigger (A-F053), but
  starting at frame 0 of the block, not at the choking step's offset. A same-block loser's Amplifier is still
  retriggered at its step. A hard cut, the voice's own release, a 43- or 45-sample close and a close at the step
  offset all fail.
- **Lifecycle (A-F077).** Tracks in other groups are unaffected (bit-identical). A group change applies at the next
  block. A retrigger after a choke follows the normal FULL timing.

Bit-exact: 63 cases (24 held-out, fixed before the model ran), 95,488 frames, and 3,000 random group settings
through the real resolver. 79 frames differ only in the sign of a zero at the end of a close; the cause is not
established. "Same block" assumes the resolver runs before the choked track renders, which is `likely` from the
sequencer study (S-F011, S-F050); otherwise the close comes one block later. Not covered: HALF steps, pitch ≠ 0,
the project-load path.

### Sample decoding (A-F079–A-F083)

Reviewed by the loop on 2026-12-17, on the player's load path. Model
[sample_decode.py](../../tools/player/sample_decode.py), check
[check_decode.py](../../tools/player/verify/check_decode.py) (test files built at run time).

- **Formats (A-F079).** Chosen by file extension only: `.wav`, `.aif`, `.aiff`. WAV PCM (little-endian); AIFF and AIFC
  NONE / twos / in24 (big-endian) and AIFC sowt (little-endian). 16 or 24 bit, 1 or 2 channels. Float, 8- and 32-bit,
  more than 2 channels and other compressions are refused.
- **Conversion (A-F080).** At read time, not at load: x = int × 2^−(n−1), exact in float32; mono is copied to both
  channels; zeros outside the sample.
- **Sample rate (A-F081).** Only 44,100 Hz is accepted; other rates are refused at load (the track stays silent).
  No resampler is on the path.
- **Limits (A-F082).** At most 2,822,400 frames (64.0 s) per sample, refused (not truncated) above; all samples share
  one 256 MiB pool of 4,096-byte pages; a full pool refuses the load.
- Not examined: whether the browser or import step converts files before this loader.

### Scene change on the voice (A-F089–A-F093)

Reviewed by the loop on 2026-12-17. Model [scene_xfade.py](../../tools/player/scene_xfade.py), check
[check_scene_xfade.py](../../tools/player/verify/check_scene_xfade.py).

- **There is no crossfade in the voice (A-F090).** At the scene offset the sounding voice gets the Amplifier's
  44-sample close (the retrigger and choke primitive). At offset + 44 the track swaps to the new scene's sample,
  stretch settings and Amplifier curves, with the voice off; nothing fades in. A trigger pending in that block starts
  at the swap on the new sample. Old and new are never heard together.
- **Lifecycle (A-F092).** A stop in the same block cancels the swap; some FULL/scene overlaps and the bypass flag
  give a hard cut with no close; the Amplifier gain carries over and new curves apply from the next trigger.
- Bit-exact over 26 sequences and held-out sets; 14 alternative laws fail (A-F091).
- Agrees with the unit: a scene switch cuts a sounding voice (A-F111, A-F113). Scope: PlayerUnit output, mode 0,
  loop off, pitch 0. A ramp in the track mixer is not ruled out.

### Track chain after the voice (A-F094–A-F098)

Reviewed by the loop on 2026-12-17. Model [track_chain.py](../../tools/player/track_chain.py) (the track part re-states
[tools/fx/track_mix.py](../../tools/fx/track_mix.py), F095–F101), check
[check_track_chain.py](../../tools/player/verify/check_track_chain.py).

- **The track hears scene changes too (A-F094).** Besides the PlayerUnit, each TrackUnit is a scene listener. On a
  change it loads the new scene's volume, pan and send (clamped) into its parameters, with the scene offset as the
  sample offset, and drops any parameter lock on them. Mute is not written there; the track reads its scene's mute
  every block. That the running app registers each track with the scene switcher is `likely` (not shown).
- **What you hear (A-F095).** Fader, pan and send each ramp linearly over 100 samples from the scene offset, only where
  the value changed, while the voice does its 44-sample close and swap (A-F090). No crossfade, fade-in or dip. Bit-exact
  through the real track block on all six outputs: 290 grid cases and held-out sets. A constant-power pan, a 128-sample
  fade-in, a dip and ramps from the swap point or block start all fail.
- **Mute (A-F096).** After the voice, fading out and in over 128 samples; the voice keeps advancing underneath. A
  per-scene mute applies from the next block.
- Not run: the Sequencer, MultiTrackUnit and the bus sum (cited from the effects study, F098), LFO modulation, inserts.

### Double step 0: the step-0 pre-echo (A-F099–A-F100)

Reviewed by the loop on 2026-12-17. Model [double_step0.py](../../tools/player/double_step0.py), check
[check_double_step0.py](../../tools/player/verify/check_double_step0.py).

At a pattern-switch wrap the Sequencer sends two FULL steps (S-F047): at offset o in block b, and at 0 in block b + 1.
In the real PlayerUnit:
- o ≤ 19: a copy starts at (b, o + 44), plays 20 − o frames at full gain, then closes over 44; the main voice starts
  at (b + 1, 44). The copy leads by exactly 64 − o samples, the same as the lateness.
- o = 20: no copy. o ≥ 21: no copy, but the old voice's gain runs on below zero to (o − 64)/44 (a phase-inverted
  tail just before the main onset), because the restarted close keeps its stored step.
- The onsets do not depend on the sample's shape, pitch or velocity, so the player cannot make the copy lead by more
  than 64 − o. The unit's 61–62-sample lead at a lateness of 50 (S-F063) therefore does not come from the player; the
  sharp-onset retake (S-F065) already put it down to the soft-onset sample.

### Retrigger sources and MIDI note → pitch (A-F201–A-F204)

Reviewed by the loop on 2026-12-17. Model [note_pitch.py](../../tools/player/note_pitch.py), check
[check_note_pitch.py](../../tools/player/verify/check_note_pitch.py). (Loop findings are numbered from A-F201 on;
A-F101–A-F200 are the unit findings.)

- **One trigger path (A-F201).** Pad hits and MIDI note-ons go through the same realtime trigger handler and become a
  FULL step (type 15) in the Sequencer's normal latch, exactly like a sequenced step. With the transport stopped the
  offset is 0 (`likely`).
- **Hand-over (A-F202).** Whatever the source and pitch: the old voice closes over 44 samples from the offset and the
  new voice starts at offset + 44 (540 cases). This is the unit's 44.4 ± 1.3 samples (S-F061). The time-stretch
  engine's state carries into the new voice (no old audio remains, but the new voice differs slightly from a fresh
  one: up to 1.2e-7 at 0 and +12 semitones, more at −24).
- **Note → pitch (A-F203).** Note-on with velocity > 0:
  - notes 0–15 trigger track n at its own pitch P;
  - notes 24–72 trigger every sample track on that channel at P + 100·s cents, where s = n − 48 in OFF, 0 in RESMPL
    and clamp(n − 48, −12, +12) in M.TMP;
  - notes 16–23 and 73–127 are ignored.
  The result is then clamped to ±2400 cents (OFF, RESMPL) or folded once by 1,200 (M.TMP). It applies to that trigger
  only; the track's PITCH setting is not changed. 1,458 real triggers bit-exact.
- **Against the unit (S-F059).** At P = −24 semitones in OFF the code gives notes 24, 36, 47 → as note 48, 49 → +1
  semitone, 23 and 73 silent, as measured. The unit's +11.25 and +23.0 semitones at notes 60 and 72 are not explained
  by this path (the code gives +12 and +24): open.

### Voice allocation (A-F205–A-F209)

Reviewed by the loop on 2026-12-17. Model [voice_alloc.py](../../tools/player/voice_alloc.py), check
[check_voice_alloc.py](../../tools/player/verify/check_voice_alloc.py) with a multi-track rig
([multitrack_rig.py](../../tools/player/verify/multitrack_rig.py)).

- **One voice per track (A-F205).** 16 sample tracks, each built at start-up with exactly one PlayerUnit (its own
  manager, Amplifier and readers). Polyphony is 1 per track; a new trigger always takes over the track's own voice.
- **No shared pool (A-F206, A-F207).** No engine-wide voice count, limit or stealing was found on the trigger and render
  paths; every track is processed every block. Only choke groups cross tracks (A-F075). 2–4 real tracks in one
  emulator, all triggered at once, each sound exactly as when rendered alone. (Scoped negative: some indirect calls
  were not resolved.)
- **A trigger during a running close (A-F208).** In a block the last FULL wins. If the previous trigger left the
  Amplifier closing (its offset ≥ 21), the new offset is ignored: the close restarts at frame 0 with the old step, the
  old voice's gain runs on through zero, the pending voice from the previous trigger never starts, and the new voice
  starts at frame 44. At exactly 20 the pending voice is dropped and the new one starts at offset + 44.

## RESMPL and M.TMP (A-F004, A-F017)

The first emulation run saw M.TMP output only zeros and RESMPL ignore pitch. The first version of this page put
that down to stretch work running on worker threads. **The review withdrew that explanation** (A-F004, emulated
scope):

- **M.TMP silence came from the rig.** It had not run the static initialiser `0x1229c`, which sets two constants
  the FGPR reads (1/32767 and 32767.0). With that initialiser run, and with no worker job run inline, the FGPR
  renders sound in the single-thread emulator, and the output depends on pitch and on speed. The speed effect
  appears only after 60 to 150 blocks, depending on the speed. The delay is the wait for the engine's first
  splice after the change (A-F025, below).
- **RESMPL ignoring pitch is firmware behaviour.** In mode 1 the setter pushes only the speed to the engine, never
  the pitch (A-F002). RESMPL renders through the Scratch engine.
- **In M.TMP the pitch reaches only the FGPR (A-F017).** It goes through FGPR vt+0x30 (`0xdba20`), which ignores
  ratios outside 0.5…2.0, flags a change at FGPR `+0x50c10` and stores the ratio as a double at `+0x50a48`. The FGPR
  processing routine `0xdcec4` then passes (speed/ratio, ratio) on to `0xd1430` and clears the flag. (The first
  review wrote (1/ratio, ratio), which is the same only at speed 1; A-F022.)
- The `0xdf20c` helpers that looked like thread synchronisation move the 3 ms crossfade ramps (A-F001).

Whether the application runs any stretch work on another thread was not tested. The earlier suggestion that the
system survey's `AudioWorkerSC3` / `AudioWorkerSC4` threads are stretch workers is not supported by anything found
so far and is withdrawn. The FGPR algorithm itself (A-H004) and RESMPL's tempo sync through the Scratch path
(A-H003) were the next steps; both are now settled (below).

### "TimeStretch is Not Ready" (A-F032–A-F034)

The error string `TimeStretch is Not Ready` has one reference, in `0x167710`, called only from the render
`0x167c00`. It fires when the track has a sample reader but the reader has no source: `PU+0xf4 != 0` and
(Scratch `+4` is 0, or the reader's slot 4 returns 0, i.e. reader `+0xc` is 0) (A-F032, static). The reader's source
is cleared on entry to open (`0xc1810`) and set on success, and cleared by close (`0xc1710`, posted to a loader
thread). It is not a worker-completion signal and not a try-lock: no lock is taken on the path. Which thread calls
open is not established.

When it fires (forced in emulation by clearing reader `+0xc`), **both channels of that block are exact zeros** and the
voice is frozen for one block: read position, manager, Scratch and FGPR state are held, and only the render counter
and the amplifier envelope advance. The next block resumes from the held state, so the voice is one block late; at
sustain that block is bit-identical to the control, in attack or release it differs because the envelope moved
(A-F033, emulated).

**There is no cross-thread hand-off inside one track's player work (A-F034, static).** A track's `PlayerUnit` render
runs inside `TrackUnit::processBlock`, either inline or as one job in the audio thread pool (the ALSA thread or one of
`AudioWorkerSC3/SC4/RC3/RC4`). The pool's execute routine `0x1539c0` spin-waits until every worker has finished its
whole job list. So the single-thread rig's order is the firmware's order for one track; the inputs that cross
threads are the reader pointers, reader `+0xc` and the setter parameters. Limit: "only `TrackUnit` calls render"
rests on a vtable-slot argument, not on resolving every virtual call.

### RESMPL audio, bit-exact (A-F020, A-F021)

**Speed law (A-F020).** Once per block, `0x167350` computes speed = float32(tempo ÷ the sample's BPM), both as
doubles (the tempo comes from the play-parameter manager, the BPM from the sample's PlaybackData); it uses 1.0 when
the BPM is 0. `0x165128` then stores it to `+0xcc` clamped to 0.25…4.0 in RESMPL (0.5…2.0 in M.TMP). `0x167ff8`
negates it when reverse is set and pushes it through `0xdf098` → `0xde328` to the Scratch engine, which sets its
rate at once (no glide). The engine's own ±8 clamp never binds in RESMPL. All 12 stores to `+0xcc` and all 4
callers of `0x165128` were checked: there is no unclamped path except a NaN tempo or BPM. Pitch does not reach the
engine in RESMPL: the output is identical at 0, +700 and −1200 cents.

**Output law (A-F021).** RESMPL's audio is the persistent Scratch model (A-F018) run at
ratio = ±clamp(float32(tempo ÷ BPM), 0.25, 4.0). Bit-exact at the Scratch output: 236,376 of 236,376 frames in the
worker's run (3 signals × 21 settings, 6 held out) and 409,968 of 409,968 in the critic's (3 new signals × 18
settings, 14 of them reverse, the clamp edges, BPM 0, a negative BPM, and 1 + 1 ulp).

- **Reverse:** a new voice starts at the sample end, the position decrements, the render uses |ratio|, and the
  cubic's phase is mirrored (t = 2(1 − f) or 2(0.5 − f) on the mirrored grid points).
- **Carried state** across back-to-back voices, forward ↔ reverse included, is bit-exact (5,032 of 5,032 frames ×
  12, critic).
- **A tempo change during a voice** applies from the first frame of the next block. One block late or early, and a
  1/512 glide, all fail. In the block where a new voice starts, the old voice's 44-frame tail runs at the old speed.

Scope: the rig's stand-ins for the reader, PlaybackData, envelope and tempo provider; up to 60 blocks; reverse never
reaching the sample start or a loop; output before the Amplifier. The model is
[scratch_persistent.py](../../tools/player/scratch_persistent.py) with `speed_mode1()`;
[check_resmpl.py](../../tools/player/verify/check_resmpl.py) checks it on 3 signals × 14 tempo, BPM and reverse
settings (157,584 of 157,584 engine samples bit-exact on 2026-12-16).

On the unit, the stretch mode made no measurable CPU difference for one short sample hit four times a second
(audio thread about 42 %, the two `AudioWorker` threads about 21 % and 17 %, in 10-second windows). A later, paired cycle
count per block with a longer sample does show a difference, and that voice work moves between threads by mode
(A-F101): see [Unit checks](#unit-checks-physical-unit-not-loop-reviewed) and
[round 3](#measured-on-a-unit-round-3-a-f101a-f107). A many-track test is still needed.

### Where the sample BPM comes from (A-F039–A-F042)

RESMPL and M.TMP divide the project tempo by the sample's BPM, `PlaybackData+0x48` (A-F020). Only `0x15d630`
produces that value; its two writers (`0x15d7c4` in the PPM and the audio-source listener `0x15ff74`) store its
return, and other writers store only 0.0. When it is 0.0, `0x15d7c4` also sets the sample's BPM display string to
"Off" (A-F039, static). The project tempo is `ClockManager+0xd0` (a double). `0x15d630` tries, in order (A-F040,
static and emulated):

1. A BPM from the reader itself (slot `+0x34`), if positive. Probably never set in 1.60 (`guess`).
2. The sample's `.wav.dat` (its info file): a non-zero `bpm` field is used as is. Otherwise
   BPM = 60000 ÷ ((1000 ÷ 44100) × (frames ÷ (bars × 4))), in double precision. The rate is a **fixed 44,100**; no rate
   is read from the sample. **4 beats per bar** is a constant, not a time-signature field. The result is accepted
   only if 30.0 ≤ BPM ≤ 440.20000000000005; otherwise, or if bars and bpm are both 0, or frames ≤ 0, the sample BPM
   is 0.0, so the speed is 1.0.
3. If the info file's sample count differs from the sample's frames (for example the info file was deleted and
   rebuilt), if there is no info file, or if the file is not `.wav`/`.aif(f)`: an estimate, the largest
   power-of-two beat count whose tempo is at most 180 BPM, written back to the info file's bar field.

The one-line form bars × 4 × 60 × rate ÷ frames used for the unit reading (A-F010) is algebraically equal but can
differ in the last bit. Checked bit-exact on the sample BPM and the written-back bar over 78 worker and 95 critic
cases, including both range edges ±1 ulp, NaN, infinity, denormals and 18 estimates; 3 beats per bar, frames − 1,
float32 arithmetic, ignoring the bpm field and skipping the 0.0 fallback all fail. Stand-in: the info-file parser
was skipped, so which file fields land in bars, bpm and sample count is static-only.

**End to end (A-F041, emulated):** with the sample BPM written by the real `0x15d7c4` inside the rig, the per-block
speed is f32(project tempo ÷ sample BPM) clamped per mode, bit-exact on 38 cases in RESMPL and M.TMP, including every
clamp edge and sample BPM 0 → 1.0. The A-F010 unit case gives 0.7455329 in both modes, consistent with the unit
reading. A NaN `bpm` field gives a NaN speed: the clamp passes NaN.

The loop's model of this law (A-F042) is not published here: its check compares against a stored record of emulator
output rather than recomputing it from the rig at run time. The law above is complete enough to reimplement.

### M.TMP audio: the FGPR engine, bit-exact (A-F022–A-F031)

**What it is (A-F022).** Despite the name, the FGPR is **not a frequency-domain engine**. It is a time-domain splice
stretcher followed by a linear-interpolation resampler. The render path is `0xdd224` → `0xdcec4`: the input comes in
through `0xde3c8` (with a look-ahead target of 14,000 frames) and is scaled by 32767. It then goes through the
stretcher `0xd7740` and the output stage `0xdc9d8`, and finally through a fixed post-filter `0xce554` when the ratio
is 1.0 or below.

- **The stretcher** runs at t = float32(speed ÷ ratio). It copies the input at unit rate out of a 25,000-frame ring
  and now and then **splices**: it jumps to a correlation-searched position and crossfades between the two read
  positions with a constant-gain window w[k] = float32(sin²(πk / (2(L − 1)))). The segment and crossfade length is
  L = 20 × a table entry, 320–1,600 frames, chosen by t and by whether the ratio is above 1.2. There is no
  sample-rate dependence.
- **The resampler** then reads that unit-rate copy with linear interpolation at step = ratio, so **pitch = ratio,
  independent of speed** (A-F024). Between splices the measured frequency is f × ratio to within 1e-6. Over a whole
  signal the splice phase jumps add up to +0.65 %.
- At pitch 0 and speed 1 the latency is zero, and the output is bit-identical to an unchanged run until the first
  splice. That rules out a transform-based engine.

**Which speed it uses (A-F023).** Each block the speed is pushed twice. The one that takes effect is the second:
`0xdf898` averages the Scratch engine's per-frame ratio table and pushes that mean to the FGPR, the last write before
the render. Forcing the other push (`0xdefb4`) to 1.0 leaves the output bit-identical. In steady state both carry the
clamped speed (A-F020).

**The speed-change delay (A-F025).** A speed change reaches the engine in the same block, but `0xd1430`
re-initialises the splice state, and the output stays bit-identical until the first splice. In blocks of 64 frames
the delay is floor(P ÷ (64 · ratio)), with P = seg ÷ |t − 1|. The worker matched 7 of 7 cases and the critic 3 of 3
new held-out ones. This explains A-F004's 60–150 blocks: for example t = 1.1 with seg = 960 gives 150.

**The splice rule (A-F028).** A segment index starts at 1, and seg = 20 × 32 or 20 × 64 = 640 or 1,280 samples.
- **Correlation search:** `0xd34a0` → `0xd2b58` → `0xd0094` computes a plain unnormalised float32 dot product,
  decimated, with sequential non-fused multiply-adds. A lag is kept if it is the first one, or if
  trunc(acc − best) ≥ 0, so ties within 1.0 go to the later lag.
- **Speeding up (t > 1):** the engine splices when the accumulator reaches seg.
- **Slowing down (t < 1):** the engine splices when the accumulator reaches −seg, but `0xd4998` may defer the splice
  (seg += next seg), depending on two 20-sample energy probes.
- **Onset gating:** a high-pass level follower can trigger a splice early. It changes output in emulation.
- **Static only:** the switch of the segment index from 0 to 1 needs a high-pass/level ratio of at least 0.22 over
  3,000 samples, which no test signal reached. A drift accumulator that subtracts at 220.5 never fired in any run;
  `guess` that it matters.

**Filters (A-F026, A-F030).** The output stage scales by float32(1/32767). It applies an anti-alias biquad only when
the ratio is above 1.0, with coefficients loaded from a table of 5 × 1,201 floats at `0x835508`, indexed by cents.
When the filter switches on or off its coefficients ramp linearly over one block. The post-filter `0xce554` is a
2-lane NEON transposed biquad with flush-to-zero. Its constant coefficients come from the engine's state in the
rig (read from the emulator at run time), not yet from a static source.

**Validation.** The stretcher, including the search, matches the real routine on 300 of 300 calls for each test
setting (impulse, sine, noise; 5 settings, 5–16 splices each), output and state (A-F029). The output stage and
filters match 19,156 of 19,156 frames over a ratio schedule that crosses 1.0 twice each way (A-F030). **The whole
engine matches the real output from voice start on 19,156 of 19,156 frames** (300 blocks) for impulse, sine, noise and
drums at 5 settings, an event sequence (tempo 1.5 → 0.7, cents −300 → +300), and the critic's 4 extra held-out
settings, with zero error (A-F031). Planted errors (a fixed ±seg jump, a fixed segment index, a normalised metric,
double accumulation, a strict tie rule, a correlation stride of +1, swapped coefficient order) are caught.

**Scope and gaps.** The run starts from a memory image taken at the first render, which stands in for the
constructor and voice-start reset. These paths were **not exercised**, so they are not verified: the index 0 → 1
switch, the 220.5 drift branch, reverse, the end of the source, zero speed, the speed-setter guard, and stereo-distinct
input (the rig's reader is mono). There are no worker threads (A-F004). The model is
[tools/player/fgpr_engine.py](../../tools/player/fgpr_engine.py) with `fgpr_inner.py` and `fgpr_output.py`;
[check_fgpr.py](../../tools/player/verify/check_fgpr.py) reruns the A-F031 comparison (the start state is read from
the emulator at run time; no memory image is stored in this repository).

**Cost (A-F027).** Instructions per 64-frame block in emulation, steady state: Scratch about 24,400 in the engine
(about 34,000 in total), FGPR about 9,400 (19,100 total) at t = 1 and 18,500 (28,400 total) at t = 2. So by
instruction count **the FGPR is not the most expensive engine**. These are emulator counts, not CPU time on the unit.

## Unit checks (physical-unit, not loop-reviewed)

Checks made on one SP-16 on 1.60 on 2026-12-16. They were not reviewed by the worker/critic loop and have no A-F
numbers; the recordings and scripts are not published. Details:
[findings ledger, round 3](../../research-notes/AE-sample-player/findings-ledger.md#2026-12-16-physical-unit-round-3-unit-checks-not-loop-reviewed).

| Check | Result | Evidence |
|---|---|---|
| Retrigger on a sample track (S-F050) | confirmed: over 7 double hits on track 1 the old voice fades linearly over 44.4 ± 1.3 samples (43–47) and the new voice starts at the end of the fade (−1.3 ± 1.5 samples); track pitch not verified. The gaps between live pad hits were whole 64-sample blocks in 10 of 10 cases | physical-unit, one unit |
| Double step 0 at a pattern switch (S-F047, S-F051, S-F063) | measured: with one track alone, the wrap after a switch came 50 ± 1 samples late, with a quiet early copy of the sample start 61–62 samples before the main attack (8 of 8; the copy's position does not match the model). A first try on the full mix (new grid 43.8–59.4 samples after the old boundary, ±14 within the block) was inconclusive. Captures: [unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md) | physical-unit, one unit |
| MIDI note → pitch | note 48 = track pitch, 49 = +1 semitone; working rule pitch = track pitch + (note − 48), clamped ±24 (`likely`), notes 24–72; not traced in code | physical-unit, one unit |
| PEQ start-up dip (H030, F226) | measured at the first switch-on only: gain down to ≈ 0.44 (−7.2 dB), below 0.9 for ≈ 1.3 ms, none at the second switch-on (`likely`). An earlier try saw no dip (< 0.5 dB, n = 2) because the switch-on instant was unknown (F225). Captures: [unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md) | physical-unit, one unit |
| CPU per stretch mode | per-mode totals and per-thread split are A-F101 ([round 3](#measured-on-a-unit-round-3-a-f101a-f107)). Inside the stretch-engine code about equal (54k / 58k / 56k), so M.TMP's lower total comes from elsewhere (open). The `AudioWorker` threads carry voice work in OFF and RESMPL, but not as time-stretch workers (A-F001). Same direction as A-F027 (emulated instruction counts), not directly comparable | physical-unit, one unit |
| Tempo shown as 120.0 | 120.00026764904979 BPM internally | physical-unit, one unit |

## Measured on a unit, round 3 (A-F101–A-F107)

One SP-16 on 1.60, output 1 recorded, every setting set back afterwards; physical-unit evidence, not reviewed by
the loop; labels as in the ledger. Capture list: [unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md).

- **CPU per voice (A-F101).** Cycles per 64-frame block added by one retriggered 2.4 s sample, summed over the ALSA
  thread and both `AudioWorker` threads (6 paired 2 s windows, mean ± sd): OFF +99.7 k ± 5.8 k, RESMPL
  +102.1 k ± 5.7 k, M.TMP +84.6 k ± 4.8 k (one block is 1.445 M cycles at 996 MHz); OFF and RESMPL are not
  distinguishable. In OFF and RESMPL about two thirds of the added cycles are on `AudioWorkerSC4`, in M.TMP about
  85 % on the ALSA thread (these include hand-off overhead). The unit's perf counts only cycles, not
  instructions, so this does not compare directly with emulator instruction counts.
- **Loop (A-F102).** LOOP ON wraps at the sample end to LOOP START with no gap or level change seen: with LOOP START 0 the
  period is the sample length (128,812 frames); with LOOP START 64,406 (CC 22 = 64) the body [64,406, 128,812)
  repeats.
- **Reverse (A-F103).** Plays from the sample end; the screen then shows START and LOOP START at the last frame.
  Two landmarks came 50 samples closer together than in the source; round 6 found no offset on an untrimmed snare
  (A-F121), so this was most likely an analysis artefact on the pulsed sample.
- **Amp envelope (A-F104, A-F105, `likely`).** At the default curve setting attack and release are straight lines
  in amplitude and take the same time for the same value: 32 → 0.30 s, 64 → ≈ 1.1 s, 96 → ≈ 2.25 s (fitted; 96 and
  127 extrapolated past the 2 s capture, 127 → ≈ 8 s). Hold 32 also lasted 0.30 s; other hold values and whether
  hold includes the attack were open here; round 4 shows hold does not start after the attack (A-F112). In GATE mode a held note was not cut by the hold, and note-off starts the
  release (release 35 ≈ 0.38 s).
- **Volume (A-F106).** Volume 50 → 25 is −12.0 dB. Resolved: track VOLUME is the mixer fader, (i/100)² from 10 to 100
  (A-F086); on the unit the mixer table at `0x83e050` fits from 127 down to 1, with fixed dB steps below 10
  (A-F170). The earlier comparison used the velocity law.
- **Scene (A-F107, inconclusive).** CC 0 = 1 did not move the SCENE display with the transport stopped, so the
  scene crossfade was not measured. Round 4 found two possible causes, not separated: scene 02 did not exist, and CC 0
  alone did not switch even when it did; CC 0 + CC 32 did (S-F064).

## Measured on a unit, round 4 (A-F108–A-F112)

Same unit, same rules (nothing saved, every setting restored). Captures listed in
[unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-4-lfo-scene-switch-hold).

- **LFO speed (A-F108; the formula `likely`).** SPEED is a period, not a rate: from SPEED 24 up, T ≈ ((SPEED + 1)/32)² s (within
  3.5 %), from 0.63 s at 24 to 16.0 s at 127. SPEED 0 is 16 Hz, 8 is 0.126 s, 16 is 0.316 s. CC 60 sets SPEED,
  CC 61 sets DEPTH as value − 64. In Trigger mode each note starts the LFO at phase 0.
- **LFO depth on volume (A-F109, `likely`).** At track volume 32, and given A-F106's square law (confirmed for volumes 10–100, A-F086, A-F170), the volume swings
  by ±2 × DEPTH steps and is clipped at 0; negative DEPTH inverts it. Whether the swing scales with the track volume
  is open.
- **LFO shapes (A-F110, `likely`; RANDOM `guess`).** SINE and TRIANGLE start at 0 and rise. SAW falls from +1. SQUARE, PULSE25 and PULSE12
  are high for the first 50 %, 25 % and 12.5 % of the period. RANDOM looks like sample and hold.
- **Scene switch (A-F111, `guess`).** With the transport stopped, a sounding looped voice was cut abruptly around a
  switch to a scene where the track's volume differs; switching back did not restart it. In one take the cut
  matched the switch, in the other it came 0.44 s earlier, which is not explained. Because the voice never
  sounded under the new scene, a crossfade could not be seen.
- **Hold (A-F112, `likely`).** Hold does not start after the attack: attack 32 + hold 32 ends at 0.30 s, as does
  hold 32 alone. Read with A-F104's one take, hold 64 ≈ 1.1 s, the same as attack and release 64.

## Measured on a unit, round 5 (A-F113–A-F119)

Same unit, same rules (nothing saved, every setting restored, the temporary scene 02 deleted). Captures listed in
[unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-5-scene-switch-while-playing-lfo-sync-modes-and-destinations).
The LFO results are gathered on [lfo.md](lfo.md).

- **Scene switch while playing (A-F113, `likely`).** With the transport running, CC 0 + CC 32 to a scene where
  the track's volume differs cut a MIDI-started looped voice abruptly, about 33–42 ms (±≈ 8 ms) after the send. Stopped,
  the cut came about 8–11 ms before the send time measured from the note. CC 32 alone did not cut the voice. Round 4's 0.44 s early cut did
  not recur in four takes. No fade and no move towards the new volume was seen before the cut, so the crossfade
  question stays open for this kind of voice. A sequenced voice behaves differently: the pattern restarts with the
  new scene's volume (S-F066).
- **LFO (A-F114–A-F118, `likely` unless stated).** With SYNC on, SPEED is a length in 16ths (periods confirmed at
  1, 2, 4 and 16); Free mode runs on through notes, Trigger restarts, Sample & Hold holds one value per note; on
  volume the swing is ±2 × DEPTH steps at any track volume; on pan ±DEPTH steps with a balance law on output 1; on
  pitch ±DEPTH × 3/8 semitone. Details on [lfo.md](lfo.md).
- **Reverse on a trimmed sample (A-F119).** The screen mirrors the region (START becomes START + LENGTH, LOOP START
  keeps its distance from the start); in one take with three notes the reversed voice gave only a faint blip per note (≈ −62 dBFS, against
  −9.7 dBFS forward). A-F103's
  50-sample offset could not be re-tested.

## Measured on a unit, round 6 (A-F120–A-F126)

Same unit after a power cycle, same rules (nothing saved, every setting restored), both outputs recorded. Captures
listed in [unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-6-pan-on-both-outputs-reverse-retests-trigger-restart-sync-list).
Most takes use a short sustained loop (track 9 cut to 1,216 frames, HOLD INF) so that levels are steady.

- **Pan (A-F120, `likely`).** PAN is a balance law: at p steps right the left output is (64 − p)/64 and the right
  stays at full level, mirrored to the left; centre is full level on both; CC 10 = 127 silences the left. The LFO on
  pan swings ±DEPTH steps on both outputs.
- **Reverse (A-F121, A-F122, `likely`).** On an untrimmed snare, the reversed voice's landmarks match the reversed
  source to within 0.1 sample over 6,144 frames, so A-F103's 50-sample offset was most likely an analysis artefact. A-F119's near-silent reverse
  was the amp envelope: with HOLD 0 and RELEASE 24 the voice ends after ≈ 0.2 s, while the reversed region (a decay
  played backwards) is still quiet; with HOLD INF it plays at full level. Moving START while reversed drags LOOP
  START along.
- **LFO (A-F123–A-F126).** Trigger mode restarts within a few ms of each note's sound (27 notes, `likely`; round 5's 0.15 s lead did
  not recur); the SYNC list has exactly 12 entries, entry ⌊CC × 12/128⌋ (`confirmed`); on volume the LFO clamps at
  127 (`likely`); on VELOCITY no change was seen, but note velocity did not change the level on that track either
  (inconclusive). Details on [lfo.md](lfo.md).

## Measured on a unit, round 7 (A-F140–A-F145)

Same unit, process and rules as round 6. Captures are listed in
[unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-7-lfo-destinations-velocity-note-off).

- **Velocity (S-F071, `likely`).** The amp envelope's VELOCITY setting sets the voice level: 64 is 6.9 dB below
  127, 1 is 49.9 dB below, and 0 is silent. Incoming note velocity (30–120) made no difference.
- **LFO destinations (A-F140–A-F144, `likely`):**
  - VELOCITY: no effect, settling A-F126 (corrected in round 8: the LFO was 0 at every note-on, A-F150).
  - LENGTH: about 19 frames per DEPTH step on the test track.
  - LOOP START: shortens the loop in both half-cycles.
  - START: sampled at note-on, so no effect in Trigger mode (SINE, phase 0).
  - HOLD: no change in note length (corrected in round 8: that take ran on ATTACK, A-F146).
- **PHASE OFFSET (A-F145):** 0–99. Details on [lfo.md](lfo.md).

## Measured on a unit, round 8 (A-F146–A-F153)

Same unit, process and rules. Captures are listed in
[unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-8-lfo-envelope-send-fx-and-midi-destinations-phase-offset-trigger-on).
The `LfoProcessor` was traced in the code in the same round (A-F153).

- **Corrections to round 7.**
  - Its HOLD take ran on ATTACK; the screen grab of that take shows the destination (A-F146).
  - VELOCITY does work. Round 7's LFO was 0 at every note-on, and VELOCITY is read only then (A-F150).
- **Envelope destinations (A-F147–A-F150).** VELOCITY, ATTACK, HOLD and RELEASE each move about 2 steps per DEPTH
  step (127 × A), fixed at note start. For example, ATTACK 32 at DEPTH +16 equals ATTACK 64. A DEPTH change before
  the note-off does not change the release.
- **SEND AMOUNT (A-F151).** ±round(127·A) steps, every block, clamped at 127.
- **PHASE OFFSET (A-F152).** Each restart begins at OFFSET/100 of a cycle, and a change jumps a running LFO there.
- **Speed law (A-F153, `static`).** Period = 62.5 + 15,937.5·(SPEED/127)² ms, which matches the measured table.
  Details on [lfo.md](lfo.md).

## Measured on a unit, round 9 (A-F154–A-F157)

Same unit, process and rules. Captures are listed in
[unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-9-lfo-length-and-start-scales-free-mode-sample--hold-compressor-gain-pitch-bend).

- **LENGTH (A-F154).** With LOOP ON, the negative half-cycle moves the loop end by A × the loop body: about −303,
  −533 and −764 frames at DEPTH −16 on loop bodies of 1,216, 2,138 and 3,060 frames.
- **START (A-F155).** Read at note start. The whole window shifts by A × (sample length − START): ten notes at three
  START settings fit within 4 frames.
- **LOOP START and PITCH (A-F156, `static`).** LOOP START moves by |v| × (end − LOOP START), always later (v = A × the
  wave). PITCH adds int(2400·v) cents, up to ±int(2400·A).
- **Free mode and Sample & Hold (A-F157).** The phase restarts when the transport starts; S&H holds the running LFO
  at each step.

## Measured on a unit, round 10 (A-F158; A-F159 static)

Captures: [unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-10-length-positive-half-compressor-long-notes-lo-fi-preamp-delay-time).

- **LENGTH, positive half (A-F158).** With LOOP ON the loop end moves by A × (sample end − end), every block:
  +1,489, +2,233 and +4,471 frames at DEPTH +1, +2 and +4, within 4 frames of the prediction.
- **Phase reset (A-F159, `static`).** Transport start (stopped → playing) resets the LFO. With COUNT IN on, the
  reset comes at bar 1 instead, and a resume from pause keeps the phase.

## Measured on a unit, round 11 (A-F170, A-F171)

Captures: [unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-11-volume-and-velocity-laws-transport-in-insert-effects).

- **VOLUME (A-F170, `confirmed`).** CC 7 follows the 128-entry mixer table at `0x83e050` described under VOLUME,
  CC 7 above (A-F085, A-F086). Measured within 0.05 dB on both outputs, 127 down to 1, and 0 is silent.
- **VELOCITY (A-F171, `confirmed` from 127 down to 10).** The track's VELOCITY setting (CC 26) follows the Amplifier volume law
  `0x3492f8` (`tools/seq/voice_trigger.py volume()`): relative to 127, 100 is −2.33 dB, 50 is −9.67 dB, 10 is
  −35.83 dB. The emulator's −9.46 dB for 50 → 25 applied this law, which is why it differed from the −12 dB
  VOLUME measurement.
- **Insert effects** (F240–F246) are in the [effects ledger](../../research-notes/F-effects/findings-ledger.md#six-insert-effects-measured-against-the-models-on-the-unit-2026-12-17-unit-round-11).
  Round 12 (F247–F250) is in the [effects ledger, round 12 section](../../research-notes/F-effects/findings-ledger.md#saturation-point-distortion-dynamics-flanger-feedback-and-fast-phaser-rates-on-the-unit-2026-12-17-unit-round-12).
- **Round 12 (2026-12-17):** a CC 26 change under a held note does nothing; VELOCITY is taken at note start (A-F172).
  Pause and resume keep the LFO phase (A-F173). Round 14: with COUNT IN = 1 BAR the LFO resets at bar 1, not at PLAY (A-F174).

## Open questions

See [open-questions.md](../open-questions.md#sample-player) and the hypotheses list. The main ones: the FGPR paths
not yet exercised (voice-start reset, segment-index switch, reverse, end of source); the per-voice pitch path
(`+0x170`) and a stop through a real release envelope; the real reader past the sample end; which thread opens and
closes the sample reader (the not-ready case); which events reach the sample-BPM writers; loops in RESMPL and M.TMP, a retrigger while a reversed voice sounds, a
region change during a voice and the loop-sync offset; how the panel's VOLUME knob reaches the fader; the LFO (see [lfo.md](lfo.md#open-questions): the MIDI messages of the MIDI
destinations, round 5's early Trigger take, the FX scales on the unit), choke on HALF steps and at pitch ≠ 0, the unit's +11.25 / +23.0 semitones at notes 60 / 72; whether import converts files before the loader; and why the +12 unit take needs a start offset beyond
what the carried fraction from the take before would give (the takes were not recorded with the engine state
logged).

## Addresses (1.60)

| Address | What |
|---|---|
| `0x162f10` | PlayerUnit ctor (calls the manager ctor at `0x1630ac`) |
| `0x165210` → `0x164ca4` | stretch setter (mode, cents, speed) |
| `0x1680a8` → `0xdfb6c` | FGPR selector (manager `+0x1c`) |
| `0x167ff8` | pushes the pitch or speed to the engines: ratio in OFF, speed in RESMPL, ratio and speed in M.TMP (negated per mode when reverse is set) |
| `0x167350` | per-block speed in RESMPL and M.TMP (tempo ÷ sample BPM) |
| `0x165128` | stores the per-block speed, clamped per mode |
| `0x166ed0` → `0x16700c` | new-voice path: applies a parked setter request (`+0x1e0`) |
| `0x167c00` | PlayerUnit render |
| `0x15edec` | voice parameters: start, end (start + length, clamped), loop start, loop flag |
| `0x166948` | voice start: copies the pending region fields into the voice |
| `0x166b04` | loop setup (loops shorter than 128 frames disabled) |
| `0x1664a0`, `0x1677c4` | loop-off end: zero fill after the frame on the end, then the voice stops |
| `0x165a2c` | reverse setter (pending `+0x16c`, live `+0x96`) |
| `0x167924` | Amplifier stage of the PlayerUnit render |
| `0xc9068`, `0xc97dc` | Amplifier stage dispatch, Amplifier trigger (latches the volume) |
| `0xc862c`, `0xc87b0`, `0xc8894` | attack, hold, release |
| `0x8a8a08` | envelope time table (attack `+0x240`, hold/release `+0x440`) |
| `0x3492f8` | volume law |
| `0x16435c` | volume input: clamp(volume index + LFO, 0, 127) |
| `0xde63c` | Scratch ratio smoother (never engaged in OFF mode) |
| `0x135da0`, `0x1358b8` | LfoProcessor ctor, processBlock |
| `0x156ca4` | PPM LFO listener: sets one PlayerUnit LFO term per call |
| `0x164b34`, `0x164b9c` | LFO pitch term, pitch + LFO clamp and ratio |
| `0x1c3d38` | choke resolver (called by the Sequencer once per block) |
| `0x1c9e2c` | choke-group setter (clamps −1…7) |
| `0xc021c`, `0xbcae8` | sample loader, decoder factory |
| `0xbf230` | 44,100 Hz rate test |
| `0x14689c` | MIDI-in CC dispatcher |
| `0x145250`, `0x145014` | CC 7 (VOLUME) and CC 26 (VELOCITY) handlers |
| `0xe9e48`, `0x83e050` | fader gain, fader table (VOLUME) |
| `0x15a510`, `0x165ef8` | scene listener, PlayerUnit scene setter |
| `0x1cc1c0`, `0x1c8634` | TrackUnit scene listener, scene → volume / pan / send |
| `0x1565f8` | FULL-step latch (sequenced, pad and MIDI triggers) |
| `0x16a4b4`, `0x16b768` | realtime trigger handler (pads, MIDI notes) |
| `0x1648d4` | pitch setter (clamp or fold) |
| `0x1bc7c8`, `0x1bacec` | track builder, per-track construction (one PlayerUnit each) |
| `0x84a2d8`, `0x84a3a0` | SEMI (49 floats) and CENT (100 floats) pitch tables |
| `0xdeb68` | time-stretch manager ctor (allocates the FGPR block at `0xdec2c`–`0xdec3c`) |
| `0xdf20c` | manager render (applies the crossfade ramps) |
| `0xdf098`, `0xdefb4` → `0xde328` | ratio and speed routing to the engines |
| `0xdba20` | FGPR vt+0x30: takes the ratio in M.TMP; loads the anti-alias coefficients (`0xce8f4`) for cents ≥ 0 |
| `0xdd224` → `0xdcec4` | FGPR render and processing routine |
| `0xd1430`, `0xd7740` | FGPR stretcher set-up (segment tables, re-initialised on a speed change) and stretcher |
| `0xd34a0` → `0xd2b58` → `0xd0094` | FGPR correlation search (schedule, step and onset scan, dot product) |
| `0xd4998`, `0xcf9e8`, `0xd7440` | FGPR splice for t < 1, jump for t > 1, segment-index level test |
| `0xdc9d8`, `0xce69c`, `0xce554` | FGPR output stage, anti-alias biquad, post-filter (ratio ≤ 1) |
| `0x835508` | FGPR anti-alias coefficient table (5 × 1,201 floats) |
| `0xdf898` | per-block mean of the Scratch ratio table, pushed to the FGPR as its effective speed |
| `0xdfb6c` | the only writer of the engine selector (`+0x1c`; passes 0 or 1, so Scan is never selected) |
| `0xe01cc` | TimeStretchScan rate setter (the only Scan routine that runs) |
| `0xdd9a8` | stereo gain-ramp ctor (3 ms crossfade; not a worker) |
| `0xdc034` | FGPR ctor (builds the FGPR in place in its block) |
| `0x1229c` | static initialiser the FGPR needs (sets two constants) |
| `0xe0554` | TimeStretchScratch ctor |
| `0xe0d10` | TimeStretchScratch render (end of output at `0xe0fd4`) |
| `0xe09a0` | half-band grid routine (coefficients in the literal pool at `0xe0880`) |
| `0xe0458` | tone-section coefficient routine |
| `0xe1104` | gain law and coefficient update |
| `0xde7bc` | `TimeStretch::updateParameterTables` (per-frame position tables; ratio-1 snap at `0xde904`–`0xde954`) |
| `0x12cd0` | static initialiser for the cubic constants |
