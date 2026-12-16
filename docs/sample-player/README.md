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
reader against its analysis outputs, not by the loop. Rounds 4–6 (A-F108–A-F126) were checked the same way. The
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
- **Model and check.** [tools/player/scratch_engine.py](../../tools/player/scratch_engine.py) is the OFF-mode
  engine. [tools/player/verify/check_scratch.py](../../tools/player/verify/check_scratch.py) runs it against the
  real routines. Both read their constants from your own 1.60 file. See [tools/player/](../../tools/player/).

## Status

| Area | State | IDs |
|---|---|---|
| Which engine each TIME STRETCH setting uses | confirmed (code, emulation and unit): OFF and RESMPL Scratch, M.TMP FGPR; Scan never ran | A-F001, A-F002, A-F009 |
| Pitch ratio law (cents → ratio) and range per mode | confirmed, bit-exact | A-F003, A-F011 |
| Speed in RESMPL / M.TMP | confirmed in emulation: recomputed every block from tempo ÷ sample BPM; on the unit `likely` project BPM ÷ sample BPM (one sample) | A-F002, A-F010 |
| OFF-mode engine (resampling): position, interpolation, pitch-down filtering | confirmed, bit-exact for a fresh voice (with NEON flush-to-zero) | A-F005–A-F008 |
| OFF-mode engine on a real unit | likely: null test matches at +7 and −12 semitones | A-F013, A-F014 |
| State carried from one voice to the next | confirmed in emulation for constant-pitch voices: fraction, gain and sections carry; ratio-1 snap | A-F015, A-F016, A-F018, A-H016 |
| RESMPL and M.TMP audio (Scratch / FGPR engines) | open; the earlier "worker thread" explanation is withdrawn | A-F004, A-F017, A-H003–A-H005 |
| Reverse, loop, start/end, sample edges, pitch change mid-voice | open; on a unit loop wraps to LOOP START with no level change and reverse plays from the end and, on an untrimmed sample, reads the reversed region to within 0.1 sample; on a trimmed sample REVERSE mirrors the region on screen, and a short amp envelope can end the voice before the reversed region gets loud | A-H007, A-H008, A-F102, A-F103, A-F119, A-F121, A-F122 |
| Envelope curves, velocity, glide, LFO, choke, sample decoding | open; on a unit (`likely`) attack and release are linear and share their times, hold counts from note start, GATE note-off starts the release; volume 50 → 25 is −12.0 dB; LFO ([lfo.md](lfo.md)): period law, SYNC in 16ths, seven shapes, Trigger / Free / Sample & Hold, a 12-entry SYNC list, a fixed ±2 × DEPTH volume swing clamped at 0 and 127, ±DEPTH pan steps with a balance law on both outputs, ±DEPTH × 3/8 semitone pitch, Trigger restart at the note's sound | A-H009–A-H014, A-F104–A-F106, A-F108–A-F110, A-F112, A-F114–A-F118, A-F120, A-F123–A-F126 |
| Scene crossfade on the voice | open; on a unit a scene switch cuts a MIDI-started looped voice abruptly, with no crossfade seen, with the transport stopped (A-F111) and running (A-F113, about 33–42 ms after the switch is sent); a sequenced voice restarts with the new scene's volume (S-F066) | A-H017, A-F107, A-F111, A-F113 |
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
| M.TMP | 2 | FGPR ("master tempo": pitch independent of speed); the ratio goes to the FGPR only | octave fold, then clamp ±1200 | clamp 0.5…2.0, then replaced every block as in RESMPL |

The engine that renders was shown by code hooks in emulation (A-F002): OFF and RESMPL run the Scratch render
(`0xe1374` → `0xe0d10`), M.TMP the FGPR render (`0xdd224`). The Scan engine is built but never ran in any mode.
`likely` (a worker note, not reviewed): it would need `+0x1c` = 2, and the selector routine only stores 0 or 1.
Whether anything selects it is open (A-H003).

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
  it. The published [scratch_engine.py](../../tools/player/scratch_engine.py) does **not** flush yet, so it is
  bit-exact on the noise test but not on every signal (A-F007).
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
| +12 | −30.5 dB; **−43.2 dB** with the start a third of a sample in (A-F015) | −30.5 dB | −30.5 dB |
| −12 | **−32.0 dB, gain 0.996** | −31.1 dB, gain 0.864 | −30.8 dB, gain 0.858 |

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
re-run).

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
This persistent model is not in the published tools yet (A-H016). `scratch_engine.render` takes only the carried
fraction as `f0` and starts the rest fresh, so `check_scratch.py` still reports 13,562 of 19,776 frames bit-exact
over 16 pairs; the remaining frames are the snap and the carried gain.

## RESMPL and M.TMP (A-F004, A-F017)

The first emulation run saw M.TMP output only zeros and RESMPL ignore pitch. The first version of this page put
that down to stretch work running on worker threads. **The review withdrew that explanation** (A-F004, emulated
scope):

- **M.TMP silence came from the rig.** It had not run the static initialiser `0x1229c`, which sets two constants
  the FGPR reads (1/32767 and 32767.0). With that initialiser run, and with no worker job run inline, the FGPR
  renders sound in the single-thread emulator, and the output depends on pitch and on speed. The speed effect
  appears only after 60 to 150 blocks, depending on the speed; why it is delayed is open.
- **RESMPL ignoring pitch is firmware behaviour.** In mode 1 the setter pushes only the speed to the engine, never
  the pitch (A-F002). RESMPL renders through the Scratch engine.
- **In M.TMP the pitch reaches only the FGPR (A-F017).** It goes through FGPR vt+0x30 (`0xdba20`), which ignores
  ratios outside 0.5…2.0, flags a change at FGPR `+0x50c10` and stores the ratio as a double at `+0x50a48`. The FGPR
  processing routine `0xdcec4` then passes (1/ratio, ratio) on to `0xd1430` and clears the flag.
- The `0xdf20c` helpers that looked like thread synchronisation move the 3 ms crossfade ramps (A-F001).

Whether the application runs any stretch work on another thread was not tested. The earlier suggestion that the
system survey's `AudioWorkerSC3` / `AudioWorkerSC4` threads are stretch workers is not supported by anything found
so far and is withdrawn. The FGPR algorithm itself (A-H004) and RESMPL's tempo sync through the Scratch path
(A-H003) are the next steps.

On the unit, the stretch mode made no measurable CPU difference for one short sample hit four times a second
(audio thread about 42 %, the two `AudioWorker` threads about 21 % and 17 %, in 10-second windows). A many-track test is
still needed. A later, paired cycle count with a longer sample did separate the modes (A-F101, below).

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
- **Volume (A-F106).** Volume 50 → 25 is −12.0 dB, consistent with a square law (`guess` beyond that one ratio).
- **Scene (A-F107, inconclusive).** CC 0 = 1 did not move the SCENE display with the transport stopped, so the
  scene crossfade was not measured. Round 4 found two possible causes, not separated: scene 02 did not exist, and CC 0
  alone did not switch even when it did; CC 0 + CC 32 did (S-F064).

## Measured on a unit, round 4 (A-F108–A-F112)

Same unit, same rules (nothing saved, every setting restored). Captures listed in
[unit-captures-2026-12-16.md](../../research-notes/AE-sample-player/unit-captures-2026-12-16.md#round-4-lfo-scene-switch-hold).

- **LFO speed (A-F108; the formula `likely`).** SPEED is a period, not a rate: from SPEED 24 up, T ≈ ((SPEED + 1)/32)² s (within
  3.5 %), from 0.63 s at 24 to 16.0 s at 127. SPEED 0 is 16 Hz, 8 is 0.126 s, 16 is 0.316 s. CC 60 sets SPEED,
  CC 61 sets DEPTH as value − 64. In Trigger mode each note starts the LFO at phase 0.
- **LFO depth on volume (A-F109, `likely`).** At track volume 32, and given A-F106's square law, the volume swings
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

## Open questions

See [open-questions.md](../open-questions.md#sample-player) and the hypotheses list. The main ones: the FGPR
algorithm and whether Scan is ever selected; RESMPL's tempo sync; publishing the persistent-engine model and
extending it to pitch changes during a voice; reverse, loop, start/end and sample-end behaviour; envelope curves
(and where the Amplifier factor 0.76454 comes from), velocity, glide, the LFO (see [lfo.md](lfo.md#open-questions): `speedRemap`, the Trigger-mode
restart offset of round 5's one take, the destinations not yet measured), choke, the scene crossfade (a MIDI-started voice is cut, not
faded); how non-44.1 kHz and 16-bit samples are converted; and why the +12 unit take needs a start offset beyond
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
| `0x166ed0` → `0x16700c` | new-voice path: applies a parked setter request (`+0x1e0`) |
| `0x167c00` | PlayerUnit render |
| `0x84a2d8`, `0x84a3a0` | SEMI (49 floats) and CENT (100 floats) pitch tables |
| `0xdeb68` | time-stretch manager ctor (allocates the FGPR block at `0xdec2c`–`0xdec3c`) |
| `0xdf20c`, `0xdf898` | manager render paths (`0xdf20c` applies the crossfade ramps) |
| `0xdf098`, `0xdefb4` → `0xde328` | ratio and speed routing to the engines |
| `0xdba20` | FGPR vt+0x30: takes the ratio in M.TMP |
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
