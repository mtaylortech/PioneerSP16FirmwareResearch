# Sample player in firmware 1.60

How the TORAIZ SP-16 application turns a sample into a voice: the per-track `PlayerUnit`, its time-stretch
manager and three stretch engines, the pitch and speed laws, and the resampling engine used when TIME STRETCH is
OFF. This page is the first part of a wider audio-engine study. It covers what is established so far and lists
what is still open, so treat it as work in progress.

**Scope: firmware 1.60 only.** Every address is a virtual address in the 1.60 `EP085_Main_R` (12,000,396 bytes,
SHA-256 `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`). Every address is
wrong for every other version. No firmware bytes, no disassembly and no decompiled listings are reproduced here.
Read [DISCLAIMER.md](../../DISCLAIMER.md) first.

**Review status.** These are worker results from one research session (2026-12-16). Unlike the effects and
sequencer pages, they **have not had a critic review yet**. The emulated results are reproducible with the check
script below; the unit results come from one SP-16 and one sample.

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
| Which engine each TIME STRETCH setting uses | confirmed (code and unit) | A-F001, A-F002, A-F009 |
| Pitch ratio law (cents → ratio) and range per mode | confirmed, bit-exact | A-F003, A-F011 |
| Speed in RESMPL / M.TMP | likely: project BPM ÷ sample BPM (unit, one sample) | A-F010 |
| OFF-mode engine (resampling): position, interpolation, pitch-down filtering | confirmed, bit-exact for a fresh voice | A-F005–A-F008 |
| OFF-mode engine on a real unit | likely: null test matches at +7 and −12 semitones | A-F013, A-F014 |
| State carried from one voice to the next | read fraction confirmed; the rest open | A-F015, A-F016, A-H016 |
| RESMPL and M.TMP audio (Scan / FGPR engines) | open: their work runs on worker threads | A-F004, A-H003–A-H005 |
| Reverse, loop, start/end, sample edges, pitch change mid-voice | open | A-H007, A-H008 |
| Envelope curves, velocity, glide, LFO, choke, sample decoding | open | A-H009–A-H014 |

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
| `+0x96` | reverse flag (the speed is negated when set) |
| `+0xfc` | time-stretch manager |

The stretch setter is `0x165210` (this, mode, cents, speed), the body of the task
`AsyncTaskWithArgs<PlayerUnit, tuple<enum_TimeStretchMode, int, float>>`. It writes the fields above, then tells
the manager whether to use the FGPR engine (`0x1680a8` → manager `+0x1c`).

### The time-stretch manager (A-F001)

The manager (ctor `0xdeb68`, 0xa8 bytes) is built for every track, and builds all three engines whatever the mode:

| Manager offset | Object | Notes |
|---|---|---|
| `+4` | `TimeStretchFGPR` (vt `0x83b6f0`) | allocates a 0x50c48-byte block (about 323 KB) per track |
| `+8` | `TimeStretchScratch` (vt `0x83bb10`, ctor `0xe0554`) | the OFF-mode engine |
| `+0xc` | `TimeStretchScan` (vt `0x83baa8`) | |
| `+0x38`, `+0x68` | worker objects named `TimeStretchManagerMT` and `TimeStretchManagerScratch` | built by `0xdd9a8` |

Every pitch or speed change is pushed to all three engines. So 16 tracks hold about 5 MB of FGPR buffers even if
no track uses M.TMP.

### What each TIME STRETCH setting does (A-F002, A-F009, A-F010)

| Screen | `+0xb8` | Engine | Cents range law | Speed |
|---|---|---|---|---|
| OFF | 0 | Scratch: pitch by resampling, so pitch also changes length | clamp to ±2400 | forced to 1.0 |
| RESMPL | 1 | selector 0 (Scratch/Scan path) | octave fold: if \|c\| > 1200, move 1200 towards 0; no clamp | clamp 0.25…4.0; on the unit = project BPM ÷ sample BPM; PITCH is greyed out |
| M.TMP | 2 | FGPR ("master tempo": pitch independent of speed) | octave fold, then clamp ±1200 | clamp 0.5…2.0 |

The screen labels and the mode values were read together on a unit (the encoder does not wrap). The speed law
(project BPM ÷ sample BPM) is `likely`: one sample at one tempo (0.7455 = 120 ÷ 160.96, where 160.96 is the
tempo implied by the sample's info file, a quarter bar). In mode 1 the fold has no clamp, so cents of +2500 or
more, or −2401 or less, would index past the pitch tables and read neighbouring memory. Whether the UI can reach
that is open (`likely` not).

### Pitch ratio law (A-F003, A-F011)

ratio = float32(SEMI[⌊c / 100⌋ + 24] × CENT[c mod 100]), floor division, where SEMI is 49 floats at `0x84a2d8`
(equal to float32(2^((i − 24) / 12))) and CENT is 100 floats at `0x84a3a0` (equal to float32(2^(i / 1200)),
except entry 2, which is 1 ulp off). Not `pow()`. Bit-exact against the real setter in 7,350 cases (every cent
from −2600 to +2600 in mode 0, steps of 7 cents from −3700 to +3700 in modes 1 and 2, and the speed clamps).

On the unit, the on-screen PITCH maps linearly to cents (0.1 on screen = 10 cents), and the PlayerUnit's pitch
fields change only when a note is triggered: turning PITCH alone leaves them unchanged until the next hit.

## The OFF-mode engine: TimeStretchScratch (A-F005–A-F008)

This is the engine used with TIME STRETCH OFF, which is the default for one-shot drums. It is reconstructed
bit-exact for a fresh voice at a constant pitch, forward play
([scratch_engine.py](../../tools/player/scratch_engine.py)). Per output frame:

1. **Read position (A-F008).** A float32 fractional accumulator: f = f32(f + ratio), n = ⌊f⌋, I += n,
   f = f32(f − n). The first frame is at I + f = ratio, so at pitch 0 the voice starts at sample 1, matching S-F050.
   A double-precision accumulator does not match.
2. **2× half-band grid.** The engine builds a grid at twice the sample rate: even points are x[j] × 0.5, odd points
   are a 23-tap symmetric half-band FIR (11 coefficient pairs plus a centre of 0.5) between x[j] and x[j + 1].
3. **4-point cubic on that grid**, with t = 2f on points 2I − 1…2I + 2 when f < 0.5, and t = 2f − 1 on points
   2I…2I + 3 when f ≥ 0.5. The cubic's constants (2, 1/6, 1/2) are built by the static initialiser `0x12cd0`.
4. **Gain and tone sections.** For ratio ≥ 1 the gain G is 2.0 and two first-order sections pass the signal
   unchanged (apart from float rounding, which matters for bit-exactness). **For ratio < 1 (pitch down) the engine
   darkens and lowers the sound.** G drops (T(r) = 18.165·r²·(1 − 2r) below r = 0.28348, otherwise
   r·(r² + 3(1 − r)); one smoothing step from 2.0, so at −12 semitones the level drops to about 0.867), and both
   sections become a low-pass (b = 2r − 1, c = d = r; at exactly −12 semitones the FIR [¼, ½, ¼]). **Below
   ratio 0.5** (more than an octave down) a third high-pass-type section is added (b = −(0.9926 + 0.0148·r),
   c = (1 − b)/2, d = −c; coefficient routine `0xe0458`). Coefficients are recomputed only when the ratio changes
   by more than about 1.2e-7 (`0xe1104`).

Consequences a reimplementer would miss:

- **No anti-alias filtering when pitching up.** Above ratio 1 only the half-band grid shapes the signal. At whole
  octaves up (ratio 2, 4) the engine is plain decimation: an impulse stays a single frame.
- **Pitching down is not neutral**: it is filtered and quieter, by a fixed law of the ratio.
- **The engine reads ahead.** At −12 semitones an impulse's response is symmetric over 45 frames and starts 22
  frames before the impulse's nominal position.

**Validation (emulation).** The model matched the real render `0xe0d10`, captured at its output, on 387,464 frames
over 77 pitches (17 chosen, including ±1, ±2400 and the 0.283 knee at −1700/−1701, plus 60 random), both
channels, white noise: 0 mismatches. `check_scratch.py` re-runs this check with the published model file (25
pitches in `--quick`, 77 in a full run).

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

### State carried between voices (A-F015, A-H016)

The engine is one object per track, and a new voice does not reset it. **The read fraction carries over from the
track's previous voice.** On the unit, the +12 take fits only if the voice starts about ⅓ of a sample in. In
emulation, after a voice at +7 a new voice reads at a non-zero fraction instead of 0.0; after voices at whole-octave
ratios it stays 0.0. So two hits of the same pad at the same pitch can differ in sub-sample phase depending on what
the track played before; at octave ratios this changes which samples are kept, which is audible as brightness.

`scratch_engine.render` takes the carried fraction as `f0`. With it, most frames of the next voice match, but not
all: the tone sections, the gain smoother and the half-band window also carry over, and the model starts them
fresh. Two kinds of case do not fit at all yet: every voice at pitch 0 that follows a voice at another pitch, and
−12 after −7 semitones. In the pitch-0 cases the read position does not advance by whole samples during the new
voice's first blocks, so the carried state `likely` includes a glide from the previous ratio (A-F016;
`check_scratch.py` shows it: 13,562 of 19,776 frames bit-exact over 16 pairs). Modelling the engine as one persistent object is A-H016.

## RESMPL and M.TMP (A-F004, A-F012)

In emulation, M.TMP's FGPR render runs but outputs only zeros, and RESMPL ignores pitch and speed. The manager's
render (`0xdf20c`) synchronises with the two worker objects (`0xddb04`, `0xddb3c`, `0xdda84`, `0xdda60`,
`0xddaf4`). `likely`: the Scan and FGPR engines do their work on the `TimeStretchManagerMT` /
`TimeStretchManagerScratch` workers, and the audio callback only collects the results; this also makes the
system survey's `AudioWorkerSC3` / `AudioWorkerSC4` threads `likely` the stretch workers. Emulating them needs those
jobs run inline (next step, A-H003–A-H005).

On the unit, the stretch mode made no measurable CPU difference for one short sample hit four times a second
(audio thread about 42 %, the two worker threads about 21 % and 17 %, in 10-second windows). A many-track test is
still needed.

## Open questions

See [open-questions.md](../open-questions.md#sample-player) and the hypotheses list. The main ones: the Scan and
FGPR algorithms; the persistent-engine model; reverse, loop, start/end and sample-end behaviour; pitch changes
during a voice; envelope curves, velocity, glide, LFO and choke laws; how non-44.1 kHz and 16-bit samples are
converted; and why the +12 unit take needs a start offset beyond what the carried fraction from the take before
would give (the takes were not recorded with the engine state logged).

## Addresses (1.60)

| Address | What |
|---|---|
| `0x162f10` | PlayerUnit ctor (calls the manager ctor at `0x1630ac`) |
| `0x165210` → `0x164ca4` | stretch setter (mode, cents, speed) |
| `0x1680a8` → `0xdfb6c` | FGPR selector (manager `+0x1c`) |
| `0x167ff8` | pushes the ratio to the engines (negates the speed when reverse is set) |
| `0x167c00` | PlayerUnit render |
| `0x84a2d8`, `0x84a3a0` | SEMI (49 floats) and CENT (100 floats) pitch tables |
| `0xdeb68` | time-stretch manager ctor |
| `0xdf20c`, `0xdf898` | manager render paths |
| `0xdd9a8` | worker object ctor |
| `0xdc034` | FGPR buffer allocation |
| `0xe0554` | TimeStretchScratch ctor |
| `0xe0d10` | TimeStretchScratch render (end of output at `0xe0fd4`) |
| `0xe09a0` | half-band grid routine (coefficients in the literal pool at `0xe0880`) |
| `0xe0458` | tone-section coefficient routine |
| `0xe1104` | gain law and coefficient update |
| `0xde7bc` | `TimeStretch::updateParameterTables` (per-frame position tables) |
| `0x12cd0` | static initialiser for the cubic constants |
