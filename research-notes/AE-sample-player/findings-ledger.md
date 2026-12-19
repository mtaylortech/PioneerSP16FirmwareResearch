# Sample player findings ledger (firmware 1.60)

> **Editor's note (publication).** Scrubbed copy of the research ledger behind
> [docs/sample-player/](../../docs/sample-player/README.md). IDs **A-F0xx**; hypotheses in
> [hypotheses.md](hypotheses.md). Every address is for the 1.60 `EP085_Main_R` (SHA-256 `3d1392a6…5464`).
> "Emulated" = the real 1.60 routines run under unicorn with the published `tools/seq/verify` rig
> (`H011_voice_trigger.PlayerRig`: real PlayerUnit ctor, prepareToPlay, PPM, render, Amplifier and time-stretch
> manager; synthetic sample through a reader stand-in). "Unit" = one physical SP-16 on 1.60, read-only memory
> reads and the published injector, every setting restored afterwards. The unit recordings and the sample used
> (a commercial sample) are not published. Experiment scripts were consolidated into
> [tools/player/verify/check_scratch.py](../../tools/player/verify/check_scratch.py); the model is
> [tools/player/scratch_engine.py](../../tools/player/scratch_engine.py). Removed for publication: local paths.
> **Review status (2026-12-16).** The emulated findings below (A-F001–A-F008, the emulated part of A-F015, A-F016)
> were reviewed by the worker/critic research loop on 2026-12-15/16: a worker re-derived each claim with its own
> run, and an independent critic re-ran it on held-out cases and checked that planted errors were caught. The
> original entries are kept as written; where the review corrected or withdrew part of one, a
> **Withdrawn (critic, 2026-12-16)** or **Corrected (critic, 2026-12-16)** line follows it, and the full verdicts,
> plus the new findings A-F017–A-F021, are in [2026-12-16, loop review](#2026-12-16-loop-review) at the end.
> The unit findings (A-F009–A-F014, the unit part of A-F015) are physical-unit evidence and were not re-run.

## 2026-12-16, first session (A-H001, A-H002)

**A-F001: The time-stretch manager builds all three engines for every track.** PlayerUnit+0xfc is a 0xa8-byte
manager (ctor `0xdeb68`, called from the PlayerUnit ctor at `0x1630ac`). It holds
- +4: `TimeStretchFGPR` (vt `0x83b6f0`), built by `0xdc034` into a **0x50c48-byte (≈323 KB) malloc block per track**;
- +8: `TimeStretchScratch` (vt `0x83bb10`), ctor `0xe0554`;
- +0xc: `TimeStretchScan` (vt `0x83baa8`), built inline (0x74 bytes);
- +0x38 and +0x68: two worker objects built by `0xdd9a8`, named `"TimeStretchManagerMT"` and `"TimeStretchManagerScratch"`;
- +0x10 the current engine (Scratch after construction), +0x1c a 0/1 selector, +0x24/+0x28 the last ratio.
Every ratio change is pushed to all three engines (`0xdf098`, `0xdefb4` → `0xde328` on +4, +8, +0xc). Static, plus
the pointers read back from the emulated object.
**Withdrawn (critic, 2026-12-16):** +0x38/+0x68 are not worker objects but 3 ms stereo gain ramps (`0xdd9a8`), and
"every ratio change reaches all three engines" is wrong in mode 2. **Corrected:** the 0x50c48 block is allocated in
the manager ctor (`0xdec2c`–`0xdec3c`); +0x18 is the active engine index and +0x1c the requested selector. See the
loop review.

**A-F002: Stretch mode is `PlayerUnit+0xb8` (0, 1, 2), set by `0x165210` → `0x164ca4`.** Signature
`(this, IPlayer::enum_TimeStretchMode mode, int cents, float speed)`, the same as the task RTTI
`AsyncTaskWithArgs<PlayerUnit, tuple<enum_TimeStretchMode, int, float>>`. It writes +0xc0/+0xc4 (cents after the
range law), +0xc8 (pitch ratio), +0xcc (speed), then `0x1680a8(this, mode == 2)` sets manager+0x1c. The update
`0x167ff8` negates the speed when +0x96 (reverse) is set. Emulated through the real setter (3 modes × 4 settings).

| Mode | Cents range law | Speed | Manager selector | Engine whose render runs (emulated) |
|---|---|---|---|---|
| 0 | clamp to ±2400 | forced 1.0 | 0 | Scratch (slot 3 `0xe1374` → `0xe0d10`); pitch changes the output |
| 1 | if \|c\| > 1200, move 1200 towards 0 (an octave fold, no clamp) | clamp 0.25…4.0 | 0 | Scratch slot 3 runs, but pitch and speed did **not** change the output in 6 blocks (see A-F004) |
| 2 | octave fold as mode 1, then clamp ±1200 | clamp 0.5…2.0 | 1 | FGPR slot 3; output **silent** in emulation (see A-F004) |

Which on-screen setting writes which mode is not established (needs the unit or the UI code; A-H001 stays `testing`).
**Corrected (critic, 2026-12-16):** a same-mode setter call is a no-op; mode 1 pushes the speed, never the pitch;
reverse negates per mode; in modes 1 and 2 the speed is recomputed every block from tempo ÷ sample BPM. See the loop
review.

**A-F003: The pitch ratio is a two-table product, not `pow()`.** ratio = float32(SEMI[⌊c/100⌋ + 24] × CENT[c mod 100])
with floor division. SEMI (49 floats at `0x84a2d8`) equals float32(2^((i−24)/12)) exactly; CENT (100 floats at
`0x84a3a0`) equals float32(2^(i/1200)) except entry 2, which is 1 ulp off. A model with that law matched the
real setter's +0xc4 and +0xc8 **bit for bit in 7,350 cases** (mode 0, −2600…+2600 cents in steps of 1; modes 1 and 2,
−3700…+3700 in steps of 7) and every speed clamp case (0.1…5.0), except where the index leaves the table:
- mode 1 has no clamp after the fold, so folded cents ≥ +2500 or ≤ −2401 index past the tables and read neighbouring
  memory (ratio 0.0 at ±3700 in emulation). Whether the UI can reach that is open; `likely` not.

**A-F004: Modes 1 and 2 depend on worker threads that the single-thread emulator does not run.** In mode 2 the FGPR
render runs but every output frame is 0.0; in mode 1 the output ignores pitch and speed. The manager render
(`0xdf20c`) calls synchronisation helpers (`0xddb04`, `0xddb3c`, `0xdda84`, `0xdda60`, `0xddaf4`) on the two worker
objects. `likely`: Scan and FGPR do their work on the "TimeStretchManagerMT" / "…Scratch" workers and the audio
callback only collects results, so emulating them needs those jobs run inline. This also makes the survey's
`AudioWorkerSC3/SC4` threads `likely` the stretch workers (A-H005).
**Withdrawn (critic, 2026-12-16):** the worker-thread interpretation. Mode-2 silence came from the rig not running
the static initialiser `0x1229c`; mode-1 pitch invariance is firmware behaviour; the helpers move gain ramps, not
threads. The `AudioWorkerSC3/SC4` link is withdrawn with it. See the loop review.

**A-F005: The Scratch render (mode 0) is not a plain 4-point cubic.** With a unit impulse as the sample (E0 envelope,
volume index 100):
- ratio 1, 2 and 4 (0, +1200, +2400 cents): one non-zero output frame, value 0.764541 (the envelope gain at volume
  100), at frame start + 1 as in S-F050. No smoothing on integer positions, so **no anti-alias filtering when pitching
  up by whole octaves**.
- +700 cents: 16 non-zero frames; −700 and −1200 cents: 45–47 non-zero frames that ring and decay.
The code doubles the fractional position (`vadd.f64 d16, d16, d16` at `0xe0e90`), evaluates a cubic with constants
2 and 1/6 from `.bss 0xb82450` (filled by `0x12cd0`), then runs a second stage with coefficients at `[r4+0x70]+0x18…+0x30`.
Bit-exact model not built yet (A-H002 stays `testing`).
**Corrected (critic, 2026-12-16):** −700 cents gives 110 non-zero frames, not 45–47; at ratio 2 an impulse on an odd
sample gives no output at all. See the loop review.

**A-F006: …and the extra stage is FIR, not IIR.** At −1200 cents (ratio 0.5) the impulse response is **exactly
symmetric**, 45 non-zero frames centred on the expected position (peak 0.541557 at the centre, ±1 0.375807, ±2
0.071311, ±3 −0.067435, decaying to ±22 9.3e-05), and the same 45-frame shape moves by two frames when the impulse
moves by one input sample. It starts 22 frames **before** the impulse's nominal position, so the engine reads ahead
of the play position. So: a linear-phase interpolation kernel spanning about ±11 input samples (the cubic with 1/6
constants is `likely` how the kernel table is interpolated between phases), not a recursive filter. This corrects
the IIR guess first written under A-F005. Kernel table address, cutoff law and the pitch-up case still open.
**Withdrawn (critic, 2026-12-16):** "FIR, not IIR". The sections are first-order recursive (v = x − b·s,
out = c·v + d·s); they reduce to an FIR only at exactly ratio 0.5 (b = 0). The −1200 numbers above stand. See the
loop review.

**A-F007: The Scratch engine (stretch mode 0) is reconstructed, bit-exact.** Model:
[tools/player/scratch_engine.py](../../tools/player/scratch_engine.py) (constants read from your own 1.60 file). Checked against the
real render `0xe0d10` captured at the engine output: **387,464 frames, 77 pitches (17 chosen including ±1, ±2400,
−1700/−1701 at the 0.283 knee, and 60 random), both channels, white-noise source: 0 mismatches**
(experiment script; the published re-check is `check_scratch.py`). The standalone model file, which takes every constant from the app file, was
re-checked separately: 187,600 frames, 50 pitches, 0 mismatches (`check_scratch.py`, render check). Per output frame:
1. **Position** (A-F008): float32 fractional accumulator f += ratio, integer part carried out.
2. **2× half-band grid:** even points x[j]·0.5, odd points a 23-tap symmetric half-band FIR (11 coefficient pairs
   in the literal pool at `0xe0880`, centre 0.5), computed by `0xe09a0` around the read position.
3. **4-point cubic** (constants 2, 1/6, 1/2 from `0x12cd0`) on that grid: points 2I−1…2I+2 with t = 2f when f < 0.5,
   points 2I…2I+3 with t = 2f − 1 when f ≥ 0.5. So the interpolation runs at twice the sample rate.
4. **Gain G and tone sections.** For ratio ≥ 1, G = 2.0 and two first-order sections with b = c = d = 1 pass the signal
   (with float rounding, which matters for bit-exactness). **For ratio < 1 (pitch down) the engine darkens the sound:**
   G drops (law T(r) = 18.165·r²·(1−2r) below r = 0.28348, else r·(r² + 3(1−r)), then one smoothing step from 2.0)
   and both sections become a low-pass, b = 2r − 1, c = d = r (at −12 semitones exactly the FIR [¼, ½, ¼]).
   **Below ratio 0.5** (more than an octave down) a third high-pass-type section is added, b = −(0.9926 + 0.0148·r),
   c = (1 − b)/2, d = −c (coefficient routine `0xe0458`, type 1). Coefficients are recomputed only when the ratio
   changes by more than 1.19e-7 (`0xe1104`).
5. **No anti-alias filtering when pitching up.** For ratio > 1 nothing removes content above the new Nyquist except
   the half-band grid, so up-pitched samples can alias. (An audible-character fact worth checking on the unit.)
**Corrected (critic, 2026-12-16):** the gain-law knee r = 0.28348485 is −2182.39 cents, not −1700; and the model
needs NEON flush-to-zero to be bit-exact on signals other than white noise. See the loop review.
Scope: a fresh voice at a constant pitch, forward, mode 0. Not covered: reverse (+0x44 < 0 path, `0xe1020`), pitch
changing during a voice (the smoothing then spreads over several changes), loop wrap and sample edges (window refill
`0xe08f0`), and the voice-level envelope (already modelled by `tools/seq/voice_trigger.py`; at volume index 100 its
gain is 0.764541).

**A-F008: Read position law.** The per-frame position table the engine reads (+0x58 integer, +0x54 fraction, filled
by `TimeStretch::updateParameterTables 0xde7bc`) follows f = f32(f + r), n = floor(f), I += n, f = f32(f − n), with
the first frame at I + f = r (so pitch 0 starts at start + 1, as S-F050 found). Matched 2,720 of 2,720 frames over 8
pitches; a double-precision accumulator fails (2–16 of 340 match where f accumulates rounding).

## 2026-12-16, physical unit, round 2 (read-only memory scan + injector; all settings restored)

Evidence: the unit run notes, recordings and scripts (not published). One 1.60 unit, track 1 (a snare sample, quarter-bar long per its info file), project at 120 BPM.

**A-F009 (unit): the three modes are the TRACK screen's TIME STRETCH setting.** All 16 PlayerUnits were found by a
read-only scan of the running app for vtable `0x84a788`, in track order; tracks without a sample hold mode 3 and
ratio 999.0. On track 1: **OFF = 0, RESMPL = 1, M.TMP = 2** (+0xb8); the encoder does not wrap. In RESMPL the PITCH
control is greyed out. Together with A-F002: OFF = Scratch engine, pitch changes speed; RESMPL = tempo-synced by
resampling (speed from tempo, pitch not offered); M.TMP = "master tempo" (our reading of the abbreviation; the code has a `MasterTempoQualityManager`, F137 in the F-effects ledger), the FGPR engine, pitch
independent of speed.
This answers A-H001 except the audio of RESMPL/M.TMP.

**A-F010 (unit): speed in RESMPL and M.TMP = project BPM ÷ sample BPM.** +0xcc read 0.7455 = 120 ÷ 160.96, and 160.96
is the sample's tempo implied by its info file (a quarter bar). Supports A-H006; the formula for the sample BPM and the
emulated check are still to do.

**A-F011 (unit): on-screen PITCH maps to cents linearly (0.1 = 10 cents), ratio 2^(st/12), and +0xc4/+0xc8 are only
updated when a note is triggered.** Turning PITCH alone left the PlayerUnit unchanged until the next hit (track 2,
played earlier at −24, still showed −2400). Consistent with PPM applying pitch at trigger time (S-F050 domain).

**A-F012 (unit): stretch mode made no measurable CPU difference** for one short sample hit four times a second during
playback (ALSA thread and both AudioWorker threads, 10 s windows). Only about half a point moved between the two
worker threads in M.TMP. So FGPR's cost does not show at this load; a many-track test is still needed for A-H005.

**A-F013 (unit): recordings exist for pitch 0 (twice), +7, +12 and −12 semitones in mode OFF**, peaks about −11 dBFS
(track volume lowered to 35 during the takes, restored to 100). Duration and spectral centroid scale with the ratio;
the two pitch-0 takes agree within 0.01 dB. The null test against the A-F007 model is A-F014.

**A-F014 (unit null test, worker result): the model explains +7 and the −12 level; +12 is not explained yet.**
Recordings A-F013 against `tools/player/scratch_engine.py`, calibrated on the pitch-0 take only (DAC ≈ 66 ppm fast vs the
recorder's ADC, sub-sample start offset per take, ≈ 10 Hz AC coupling, 128-tap FIR) then held fixed; each take gets one
gain and one sub-sample offset. Residual energy vs recording (floor = pitch-0 repeat vs pitch-0: −46.8 dB; pitch-0
fit −39.4 dB):

| Take | model | linear interpolation | model without the pitch-down stage |
|---|---|---|---|
| +7 | **−42.5 dB** | −33.7 dB | −42.5 dB (identical above ratio 1) |
| +12 | −30.5 dB | −30.5 dB | −30.5 dB |
| −12 | **−32.0 dB, gain 0.996** | −31.1 dB, gain 0.864 | −30.8 dB, gain 0.858 |

- +7: the 2× half-band + cubic beats linear interpolation by 8.8 dB.
- −12: the model needs no gain correction; both alternatives need 0.86, which is the model's own pitch-down level
  drop (0.867). Strong support for the A-F007 gain law; the residual margin alone (1.2 dB; 0.9 dB against linear
  interpolation) is weak.
- +12: at ratio 2 the engine is exact decimation, and no start phase fits (the recording's alignment offset; the
  engine's carried read fraction, a different parameter, does fit: A-F015); the unit `likely` has less content above
  about 11 kHz than the model predicts. The emulated engine is bit-exact here, so the cause is `likely` outside it
  (sample decoding or load-time conversion, A-H014, or the calibration). Under test.
- −12 above 10 kHz also does not match either variant; low energy, small effect on the total.
Evidence: the unit null-test notes and scripts (not published).

**A-F015: the read position's fraction is not reset when a new voice starts; it carries over from the track's
previous voice.** Found on the unit (worker result): the +12 take fits the model to −43.2 dB, as well as +7, only if
the voice starts about ⅓ of a sample into the sound (start at 0: −30.5 dB; half a sample: −35.5 dB). Sample file
ruled out: plain WAV, 44.1 kHz, 24-bit mono, 16,439 frames, no loop/tempo chunks (`.wav.dat`: bar 0.25, bpm 0,
sampleNum 16439); 16-bit copies, a longer calibration FIR and a stale voice were all tested and do not help
(unit null-test notes).
**Confirmed in emulation** (`check_scratch.py`, carry check): after a voice at +7, a new +12 voice's first frames read at
fraction 0.666198 instead of 0.0; after +3.33 st, 0.957153; after 0 or −12 (ratios with no fractional build-up), 0.0.
The engine's accumulator lives in the per-track TimeStretch object and is only advanced, never cleared, by a trigger.
So **two hits of the same pad at a non-octave pitch can differ in their sub-sample phase**, depending on what the
track played before; at octave ratios this changes which samples are kept (audible as brightness at +12).
`tools/player/scratch_engine.py` now takes `f0` (the carried fraction). With f0 inferred from the first frame, 13,562 of
19,776 frames across 16 previous/next pitch pairs are bit-exact; the rest differ because the two tone sections, the
gain smoother and the half-band window state also carry over and the model starts them fresh (next step: model the
engine as one persistent per-track object; tracked as new hypothesis A-H016).
**Corrected (critic, 2026-12-16):** 0.666198 and 0.957153 belong to a 40-block previous voice; with
`check_scratch.py`'s 37-block voice the values are 0.991233 and 0.235367. The new pitch is applied at the trigger
(a parked setter request). See the loop review.

## 2026-12-16, publication check

**A-F016: where the fresh-state model still fails after a carried fraction.** `check_scratch.py` (full run:
ratio 7,350 cases, 0 mismatches; render 77 pitches, 288,904 frames, all bit-exact) repeats the A-F015 carry check
on 16 previous/next pitch pairs: 13,562 of 19,776 frames bit-exact, the same total as the experiment script. In 11
pairs only 0–10 frames of 1,236 differ (the tone sections and smoother). The rest fail almost completely: **every
pair whose next voice is at pitch 0** (1 of 1,236 frames each), and −7 → −12 semitones (0 of 1,236). In the
pitch-0 cases the engine's per-frame fraction table does not move by whole samples during the first blocks of the
new voice (for example 0.929 → 0.256 → 0.004 at the first three engine calls after a +7 voice), so the engine is
`likely` still gliding from the previous ratio. Ratio memory (+0x4c) and its smoothing are part of A-H016.
**Withdrawn (critic, 2026-12-16):** the glide. The pitch-0 failures are the ratio-1 snap of the carried fraction
(A-F018); −7 → −12 fails because the gain G carries over. See the loop review.

## 2026-12-16, loop review

Reviewed by the worker/critic research loop in two cycles (experiments `A-H000-review-part1-160-20261215` and
`A-H000-review-part2-160-20261215`; criteria written before testing, independent critic re-run, one rebuttal round
each, critic integrity check OK). Rig: the published `H011_voice_trigger.PlayerRig`, plus the static initialiser
`0x1229c` where stated. Only critic-CONFIRMED claims are listed as confirmed; everything else is labelled.

| ID | Verdict | Revision |
|---|---|---|
| A-F001 | confirmed, revised | +0x38/+0x68 are gain ramps, not workers; ratio routing per mode (below) |
| A-F002 | confirmed, revised | same-mode no-op; per-mode push; per-block speed in modes 1/2 |
| A-F003 | confirmed | re-run on new held-out grids |
| A-F004 | confirmed (emulated scope), interpretation withdrawn | rig artefact and firmware behaviour, not worker threads |
| A-F005 | confirmed, revised | −700 → 110 frames; odd-sample impulse dropped at ratio 2 |
| A-F006 | confirmed, scope narrowed | sections are recursive; FIR only at ratio 0.5 |
| A-F007 | confirmed, revised | knee −2182.39 cents; model needs NEON flush-to-zero |
| A-F008 | confirmed | — |
| A-F015 (emulated part) | confirmed, revised | numbers belong to a 40-block voice; parked request applied at trigger |
| A-F016 | confirmed, revised | not a glide: ratio-1 snap (A-F018) and carried gain |
| A-F017 | new, confirmed | mode-2 pitch route |
| A-F018 | new, confirmed | ratio-1 snap; persistent engine model |

**A-F001 (revised): the manager builds all three engines and two gain ramps for every track.** PlayerUnit ctor
`0x162f10` allocates 0xa8 bytes and calls the manager ctor `0xdeb68` (call at `0x1630ac`), stored at PlayerUnit+0xfc.
+4 TimeStretchFGPR (vt `0x83b6f0`; its 0x50c48-byte block is allocated in `0xdeb68` at `0xdec2c`–`0xdec3c` and built
in place by `0xdc034`); +8 TimeStretchScratch (vt `0x83bb10`, ctor `0xe0554`); +0xc TimeStretchScan (vt `0x83baa8`,
inline, 0x74 bytes); +0x10 current engine (= +8 after construction); +0x18 active index; +0x1c requested selector;
+0x24/+0x28 = 1.0. **+0x38/+0x68 are not workers:** `0xdd9a8` builds stereo linear gain ramps (named
"TimeStretchManagerMT" / "TimeStretchManagerScratch"), length u32(3.0 × 44100 / 1000) = 132 samples, start 1.0, no
thread calls. `0xdf20c` multiplies the FGPR output by the +0x38 ramp and the Scratch output by the +0x68 ramp: a 3 ms
crossfade. Ratio routing: `0xdf098` first calls FGPR vt+0x30 (`0xdba20`) with (ratio, cents) unconditionally, then
calls `0xde328` on +4/+8/+0xc only while +0x1c = 0; `0xdefb4` calls `0xde328` on all three; `0xde328` clamps to ±8.
Critic note (`likely`): two further sub-objects at +0x2c (0x28 bytes, `0xddb48`) and +0x30 (0x1c bytes, `0xddf30`).
Static + emulated.

**A-F002 (revised): stretch setter and mode table.** `0x165210` (this, mode, int cents, float speed) → `0x164ca4`.
The mode table is as first recorded, re-verified on held-out settings; manager+0x1c = (mode == 2) via `0x1680a8` →
`0xdfb6c`. The engine that renders (code hooks): modes 0 and 1 Scratch (`0xe1374` → `0xe0d10`), mode 2 FGPR
(`0xdd224`); Scan never runs. Corrections: (1) `0x164ca4` returns early when the mode is unchanged, so a same-mode call
leaves +0xb8…+0xcc unchanged; (2) `0x167ff8` pushes the ratio in mode 0, the **speed** in mode 1 (pitch never reaches
the engine in mode 1), and in mode 2 the ratio to `0xdf098` and the speed to `0xdefb4`; with reverse (+0x96) set,
modes 0 and 1 negate the pushed value, mode 2 only the speed; (3) in modes 1 and 2, `0x167350` recomputes the speed
every block as tempo ÷ the sample's BPM (1.0 if none) and passes it on, overriding the setter's speed. Emulated +
static.

**A-F003 (confirmed): the pitch ratio is a two-table product, not `pow()`.** Law as first recorded. Bit-exact
against the real setter's +0xc4/+0xc8: worker 8,492 of 8,492 (mode 0 every cent −2600…+2600; modes 1/2 steps of 7 plus
600 random held-out values), critic 6,538 of 6,538 (modes 1/2, steps of 11 from offset 3). `pow()` and truncating
division fail; planted errors in CENT[2] or SEMI[24] are caught. Out-of-table reads in mode 1 read neighbouring
words (for example a ratio of 0.0): emulated only.

**A-F004 (revised; first interpretation withdrawn): modes 1 and 2 in the single-thread rig are explained without
worker threads.** The first observations reproduce in the unchanged rig (mode 2 all 0.0; mode 1 pitch-invariant).
Mode-2 silence: the rig did not run the static initialiser `0x1229c`, which sets two .bss constants the FGPR reads
(1/32767 and 32767.0). With it run, and no worker job run inline, mode 2 outputs sound that depends on pitch and on
speed (the speed effect shows after 60–150 blocks, depending on the speed; the delay's mechanism is open). Mode-1
pitch invariance is firmware behaviour (A-F002). The `0xdf20c` helpers `0xddb04` / `0xddb3c` / `0xdda84` /
`0xdda60` / `0xddaf4` are ramp step / done / set target / set now / current value on the gain ramps, not worker
synchronisation. Whether the application runs any stretch work on another thread was not tested. Emulated scope.

**A-F005 (revised): Scratch render observations (impulse).** At 0, +1200 and +2400 cents one non-zero frame: engine
output 1.0, PlayerUnit output 0.7645405530929565 (the Amplifier factor, measured, not derived; A-H009). At ratio 1
frame k reads sample k + 1. At ratio 2 the engine is pure decimation: an impulse on an odd sample gives **no
output**. +700: 15–16 frames; −1200: 45; **−700: 110** (the first "45–47" is refuted; the IIR tail runs to about
1e-38). The fraction is doubled at `0xe0e90`; the cubic constants 2, 1/6 and 0.5 come from `.bss 0xb82450` (filled
by `0x12cd0`).

**A-F006 (revised; scope narrowed): pitch-down tone sections are recursive; FIR only at ratio 0.5.** Each section is
v = x − b·s, out = c·v + d·s, s ← clamp±2(v): a first-order IIR with pole −b. At −1200 cents (b = 0) the response
is exactly symmetric over 45 frames, with the values first recorded, moves two frames per input sample, and starts
22 frames before the nominal read frame + 1. −700 and −1201 cents are asymmetric and long; the third section is
always IIR.

**A-F007 (revised): the Scratch engine (mode 0) is bit-exact in emulation.** Laws as first recorded, except: the
gain-law knee 0x3e9124ed (r = 0.28348485) is **−2182.39 cents**, not −1700; the smoothing is
g = T + (T − G_old/2)·0.0625 clamped to [0, 1], G = 2g; the third section's b is read from `0xe054c`/`0xe0550`; the
half-band coefficients are copied by the ctor from `0xe0880` into a per-object table. **The model needs NEON
flush-to-zero** (denormals become ±0 in the half-band grid, the cubic, ×G and the sections); the first noise-only
check never hit it. Worker 212,976 of 212,976 frames (3 signals, 34 pitches, 21 held out), critic 322,400 of 322,400
(4 new signals, 31 new pitches). Linear, cubic without the grid, fixed G, no third section, double sections or
position, and no flush-to-zero all fail; planted 1-ulp constants, a swapped t branch, and no smoothing, threshold
or clamp are all caught. The published model's flush constant differs from the binary's (`.bss 0xb82468`), but that
path is unreachable (state clamped to ±2). Emulated alias: a 15 kHz sine at +1200 comes out at 14,104 Hz, −0.88 dB.
Scope: fresh voice, constant pitch, forward.

**A-F008 (confirmed): read position law.** `0xde7bc`: f = f32(f + r) (running fraction at engine +0x50), n = floor(f),
I += n, f = f32(f − n); tables +0x58 (integer) and +0x54 (fraction); first frame at I + f = r. 2,004 of 2,004 at 11
pitches (3 held out); a double accumulator and f32(k·r) fail; a planted first-frame-at-0 error is caught. Exception
at ratio 1 with a carried fraction: A-F018.

**A-F015, emulated part (revised): the read fraction carries over from the track's previous voice.** In the rig's
trigger path, a setter call during a sounding voice is parked (+0x1e0 = 1); the new-voice path `0x166ed0` →
`0x16700c` sets +0xb8 = 3, calls `0x164ca4` (passing the same-mode early-out) and clears +0x1e0, so the new pitch
is applied, but engine +0x50 is not reset. 36 of 36 carried fractions were predicted bit-exact from the previous
voice's ratio and frame count; a reset model fails all 24 non-zero cases. The first numbers (0.666198 after +7,
0.957153 after +3.33 st) belong to a 40-block previous voice; with 37 blocks they are 0.991233 and 0.235367. Writers
of +0x50: the ctor (= 0) and `0xde7bc` during voices; `0xdff90` copies into it (no static reference found). Scope:
this trigger path only.

**A-F016 (revised): why the fresh-state model fails after a carry.** The 16-pair result (13,562 of 19,776 frames;
pitch-0 next voices 1 of 1,236; −7 → −12 semitones 0 of 1,236) reproduces. It is not a ratio glide and not an
unapplied pitch (the ratio is 1.0 from frame 0): the pitch-0 failures are the ratio-1 snap (A-F018), and −7 → −12
fails because the gain G (+0x80 = 1.9218) carries instead of starting at 2.0.

**A-F017 (new, confirmed): in mode 2 the pitch reaches the FGPR only through vt+0x30 (`0xdba20`).** `0xdba20`
ignores rates outside 0.5…2.0 (bounds inclusive), else sets a changed flag at FGPR+0x50c10 and stores the rate as a
double at +0x50a48; the FGPR processing routine `0xdcec4` passes (1/ratio, ratio) to `0xd1430` and clears the flag.
Emulated hooks at +700, −900, −250, +1100 and ±1200 cents. Static + emulated.

**A-F018 (new, confirmed): the ratio-1 snap, and the Scratch engine as one persistent object.** In `0xde7bc`
(`0xde904`–`0xde954`), when |ratio − 1| ≤ 2^−23 and f ≠ 1, f ← f − (f − 1)·0.0625 per frame while f > 1.0001, else
f = 1.0: a carried fraction decays by 15/16 per frame into the pitch-0 voice (0.92928 → 0.25561 → 0.00411 → 0 at the
first engine calls). A model that keeps f (+0x50), G (+0x80), +0x4c and the section states across voices, resets I at
the trigger and includes the snap is bit-exact: 39,552 of 39,552 frames (16 pairs, both channels); critic 57,880 of
57,880 (7 random 4-voice sequences). A planted snap of 1/8, a G reset or a section reset is each caught. Scope: the
rig's trigger path, constant pitch per voice, forward. That model is not published yet (A-H016). (Published later the same day: see [2026-12-16, models published](#2026-12-16-models-published).)

Not promoted (worker notes, unreviewed): where the Amplifier factor 0.76454 comes from (A-H009); the role of
`0xdff90`; a limit cycle seen at −1201 cents; the unit's scalar flush-to-zero setting.

### 2026-12-16, loop cycle A-H003 (Scan and RESMPL)

Experiment `A-H003-scan-resmpl-sync-160-20261216` (criteria written first, critic re-run, critic integrity OK).

**A-F019 (new, confirmed): TimeStretchScan is built but never renders in 1.60.** Scan (manager+0xc, vt `0x83baa8`)
becomes the current engine (+0x10) only when the requested selector is 2, or in the ctor when +0x18 is 2 (the ctor
stores 0 there). The only writer of +0x1c is `0xdfb6c`, whose only caller (`0x1680b8`) normalises its argument to 0
or 1; the selector getter's only caller also passes 0 or 1, so its selector-2 branch is dead. The Scan vtable is
referenced only in the manager ctor, and no Scan routine is called directly. `0xdf898` neither renders nor selects
(it builds per-block tables). Emulated over modes 0/1/2, reverse and mode switches, the only Scan routine that runs is
the rate setter `0xe01cc` (about once per block, via `0xde328`); the hooks were live (a planted +0x1c = 2 switches
rendering to Scan). Disclosed non-render calls: an empty slot at set-source, and the destructor. Static + emulated.

**A-F020 (new, confirmed): RESMPL tempo sync reaches the Scratch engine as one clamped per-block speed.** `0x167350`
computes speed = f32(tempo ÷ PlaybackData BPM) in double precision, or 1.0 when the BPM is 0.0, and calls `0x165128`,
which stores PlayerUnit+0xcc = clamp(speed, 0.25, 4.0) in mode 1 (0.5…2.0 in mode 2). `0x167ff8` reads +0xcc, negates
it when reverse is set, and pushes it via `0xdf098` → `0xde328` to the Scratch engine, whose rate setter `0xe02d0`
sets it at once: no glide. The ±8 clamp in `0xde328` never binds in mode 1, `0xdefb4` is not on the mode-1 path, and
pitch does not reach the engine in mode 1 (identical output at 0, +700 and −1200 cents). All 12 stores to +0xcc and
all 4 callers of `0x165128` were checked: no unclamped path except a NaN tempo or BPM. Static + emulated.

**A-F021 (new, confirmed): mode-1 output law.** The A-F018 persistent Scratch model driven at
ratio = ±clamp(f32(tempo ÷ BPM), 0.25, 4.0) is bit-exact at the Scratch output: worker 236,376 of 236,376 frames
(3 signals × 21 settings, 6 held out), critic 409,968 of 409,968 (3 new signals × 18 settings: 14 reverse, the clamp
edges, BPM 0, a negative BPM, 1 + 1 ulp). Reverse: a new voice starts at the sample end, `0xde7bc` decrements the
integer position per carry, the render uses |ratio|, and the cubic's t is mirrored (t = f32(2(1 − f)) for f > 0.5,
f32(2(0.5 − f)) for f ≤ 0.5). Carried state across back-to-back voices, forward ↔ reverse included: 5,032 of 5,032
frames × 12 (critic). A tempo change mid-voice applies from the first frame of the next block (worker 3,240 × 15,
critic 3,752 × 9, all bit-exact); one block late or early and a 1/512 glide fail. In the block where a new voice
starts, the old voice's 44-frame tail runs at the old speed. Inverted BPM/tempo, a ±8-only clamp and the mode-2
clamp fail; planted bounds (4.5/0.2), ±1 ulp, f ≥ 0.5 and a reverse start of −1 are caught. Scope: the rig's
stand-ins for reader, PlaybackData, envelope and tempo provider; up to 60 blocks; reverse never reaching the sample
start or a loop; output before the Amplifier. The persistent model is not in `tools/player/` yet (A-H016). (Published later the same day: see [2026-12-16, models published](#2026-12-16-models-published).)

### 2026-12-16, loop cycles A-H004 parts 1 and 2 (the FGPR engine, M.TMP)

Experiments `A-H004-fgpr-structure-160-20261216` and `A-H004-fgpr-model-160-20261216` (criteria written first, critic
re-run, critic integrity OK in both).

**A-F017, revised.** The first argument `0xdcec4` passes to `0xd1430` is t = speed ÷ ratio, which equals 1/ratio only
at speed 1 (A-F022).

**A-F022 (new, confirmed): the FGPR is a time-domain splice stretcher followed by a linear-interpolation resampler,
not a frequency-domain engine.** `0xdd224` → `0xdcec4`: input via `0xde3c8` (reader, 14,000-frame look-ahead target)
× 32767 → stretcher `0xd7740` → output stage `0xdc9d8` → fixed post-filter `0xce554` (only when ratio ≤ 1). The
stretcher runs at t = f32(speed ÷ ratio): unit-rate copy from a 25,000-frame ring, then a correlation-searched splice
with a constant-gain crossfade between two ring read positions. Segment/crossfade length L = 20 × a table entry (no
sample-rate dependence), 320–1,600 frames, chosen by t and by ratio > 1.2; window w[k] = f32(sin²(πk / (2(L − 1)))),
bit-exact on all 5 tables. Zero latency at t = 1, and output bit-identical to an unchanged run until the first splice,
rule out a transform-based engine. Speed setter: vt slot 11 `0xdb8f0` (guard |v| in 0.5…2). Static + emulated.

**A-F023 (new, confirmed): the effective mode-2 speed is the `0xdf898` mean-ratio push, not the `0xdefb4` push.**
Each block `0x167ff8` tail-calls `0xdefb4`, then `0xdf898` averages the Scratch ratio table and pushes the mean to the
FGPR, the last write before render. Forcing the `0xdefb4` value to 1.0 leaves output bit-identical; forcing the
`0xdf898` value changes it. In steady state both carry the clamped speed (A-F020). Static + emulated.

**A-F024 (new, confirmed): mode-2 pitch and speed laws.** Output = linear resampling (step = ratio) of a unit-rate
copy between splices: frequency f × ratio within 1e-6 (worker, ratio 0.5–2) and 4e-5 (critic, held-out 300 Hz),
unchanged across speed 0.5–2; mode 1 measured the same way follows speed, so the method discriminates. Over a whole
signal splice phase jumps give up to +0.65 %. Input consumed per output frame = speed in 19 of 20 settings (a speed-0.5
sine shows a 737-frame transient over 40 blocks, cause unknown). Emulated.

**A-F025 (new, confirmed): the mode-2 speed-change delay is the first splice after the change.** The change reaches
the engine in the same block; `0xd1430` re-initialises, and output stays bit-identical until the accumulator
(+= t − 1 per stretcher frame) reaches seg. Delay in 64-frame blocks = floor(P ÷ (64 · ratio)), P = seg ÷ |t_new − 1|:
worker 7 of 7 (20–80 blocks, 2 held out), critic 3 of 3 new held-out cases. Explains A-F004's 60–150 blocks. Scope:
changes from t ≈ 1, blocks of 64. Emulated + static.

**A-F026 (new, confirmed; limit revised by A-F030): FGPR output stage `0xdc9d8` bit-exact.** × f32(1/32767), an
anti-alias biquad (`0xce69c`) active only when the ratio is above 1.0, float32 linear interpolation and a carry
buffer. Double-precision interpolation, the form x0 + f·(x1 − x0), and no flush-to-zero fail. Emulated.

**A-F027 (new, confirmed): engine cost in emulation** (instructions per 64-frame block, steady state). Scratch about
24,415 in the engine (about 34,000 total); FGPR 9,415 (19,070 total) at t = 1 and 18,451 (28,426 total) at t = 2. The
FGPR is not the most expensive engine by instruction count. Not CPU time on the unit. Emulated.

**A-F028 (new, confirmed; static-source, exercised through A-F029/A-F031): the splice decision rule.** The segment
index starts at 1 in `0xd1430`; seg = 20 × (32 or 64) = 640 or 1,280 samples. `0xd7440` sets the next index to 1 when
Σ|HPF(mono)| ÷ Σ|mono| over 3,000 samples is at least 0.22, else 0; `0xd2b58` forces 0 when t < 1; the switch happens at
a segment boundary. Correlation search `0xd34a0` → `0xd2b58` (step and onset scan) → `0xd0094`: a plain unnormalised
float32 dot product, decimated, sequential non-fused multiply-adds; a lag is kept if it is the first or if
trunc(acc − best) ≥ 0 (ties within 1.0 go to the later lag). Jump: for t > 1 at acc ≥ seg (`0xcf9e8`); for t < 1 at
acc ≤ −seg, where `0xd4998` splices or defers on two 20-sample energy probes. Onset gating (a high-pass level
follower) exists and changes output in emulation. "The jump is always ±seg" is refuted. Limits: the 0.22 threshold and
the 0 → 1 switch are static only (level ratios seen 0.018–0.159; a 0.22 → 0.25 plant is not caught); the 220.5 drift
accumulator in `0xdd224` is a static inference (its branch never ran).

**A-F029 (new, confirmed): the FGPR stretcher, search included, is bit-exact.** Called from each captured real entry
state, the model matches real output and exit state on 300 of 300 calls × {impulse, sine, noise} × 5 settings
(including held-out t 1.90, ratio 0.84), 5–16 splices per run; the critic's re-run is byte-identical. A normalised
metric, double accumulation, a fixed ±seg jump, a window off by one, a fixed index and a 1-ulp metric error are
caught (39 of 42; the 3 misses are on an impulse, where the dot products are about 0, and all are caught on noise);
the critic's strict-tie and stride +1 plants are caught. Emulated.

**A-F030 (new, confirmed): FGPR filters bit-exact, anti-alias coefficients from table `0x835508` with a ramp.** The
coefficients are loaded by `0xce8f4` (called from `0xdba20` when cents ≥ 0) from 5 × 1,201 floats at `0x835508`; on a
state change they ramp linearly over that block. `0xce554` is a 2-lane NEON flush-to-zero transposed biquad with
constant coefficients (taken from the captured image, not yet a static source), run only when ratio ≤ 1.0. 19,156 of
19,156 frames over a 10-ratio schedule crossing 1.0 twice each way, plus 2 held out; planted errors caught. Ramp
tested only with 64-frame blocks. Emulated.

**A-F031 (new, confirmed): the whole FGPR engine (mode 2) is bit-exact from voice start.** Driven by sample data,
speed and ratio from a start image taken at the first render, the model matches the real output after the
post-filter on 19,156 of 19,156 frames (300 blocks of 64) for impulse, sine, noise and drums × 5 settings (including
the A-F024 speed-0.5 case and held-out speed 1.25 at −200 cents; the critic added 4 more held-out settings) and an
event sequence (tempo 1.5 → 0.7, cents −300 → +300); maximum error 0. A fixed ±seg jump and a fixed segment index are
caught. Not exercised, so not verified: the ctor and voice-start reset (the image stands in), the index 0 → 1 switch,
the 220.5 drift branch, reverse, end of source, zero speed, the speed-setter guard and stereo-distinct input (the
rig's reader is mono). No worker threads (A-F004). The model and its check are in the research loop's repository and
are not published here yet. Emulated. (Published later the same day: see [2026-12-16, models published](#2026-12-16-models-published).)

## 2026-12-16, models published

The loop's critic-confirmed models are now in [tools/player/](../../tools/player/README.md), with every constant and
table (half-band, gain-law and tone-section constants, pitch tables, the FGPR anti-alias table at `0x835508`) read at
run time from your own 1.60 file after a SHA-256 check. No memory image or dump is stored: the FGPR check reads the
voice-start state from the emulator at run time (published rig plus `.init_array` `0x1229c`). Runs on 2026-12-16 from
this repository, all PASS:

- `scratch_persistent.py` (A-F015, A-F016, A-F018, A-F020, A-F021), checked by `verify/check_resmpl.py`: 16 OFF voice
  pairs on one track, 115,328 of 115,328 engine samples (L+R) bit-exact; RESMPL, 3 signals × 14 tempo/BPM/reverse
  settings, 157,584 of 157,584. Failing alternatives (no ratio-1 snap, fresh second voice, BPM/tempo inverted, the
  M.TMP clamp) do not match.
- `fgpr_engine.py`, `fgpr_inner.py`, `fgpr_output.py` (A-F022–A-F031), checked by `verify/check_fgpr.py`: 19,156 of
  19,156 frames for each of 26 voices (5 settings × 4 signals, the event sequence × 2, the ratio schedule × 2), and
  every planted error caught.
- `scratch_engine.py` and `verify/check_scratch.py` are unchanged (`--quick`: render 39,096 of 39,096, PASS).

## 2026-12-16, physical unit, round 3 (unit checks, not loop-reviewed)

Physical-unit, one unit; not reviewed by the worker/critic loop, and not given A-F numbers. The recordings and
scripts are not published. Each item is labelled with its evidence class.

- **Retrigger (S-F050), physical-unit, one unit: confirmed.** Seven double hits on track 1. The old voice fades out
  linearly over 44.4 ± 1.3 samples (43–47), and the new voice starts at the end of that fade (−1.3 ± 1.5 samples).
  The track pitch was not verified. The gaps between live pad hits were whole
  64-sample blocks in 10 of 10 cases.
- **Double step 0 (S-F047, S-F051), physical-unit, one unit: inconclusive.** Pattern switches by CC 32 at QUANTIZE
  1/16 start the new grid 43.8–59.4 samples after the old boundary, with a ±14-sample spread inside the block. A
  sustained track and a clock-locked capture are needed to tell whether step 0 sounds twice. Later measured with
  one track alone: S-F063 (S-sequencer ledger).
- **MIDI note → pitch, physical-unit, one unit.** Note 48 plays at the track pitch, note 49 one semitone higher.
  Working rule: pitch = track pitch + (note − 48), clamped to ±24 semitones (`likely`), notes 24–72. Not traced in
  code.
- **PEQ start-up dip (H030), physical-unit, one unit: inconclusive.** No dip seen (< 0.5 dB, n = 2), but the
  instant the PEQ switches on is not known, so the dip may have been missed. Later measured at a first switch-on:
  F226 (F-effects ledger).
- **CPU per stretch mode, physical-unit, one unit.** The per-mode totals and per-thread placement are recorded as
  A-F101 below. Cycles inside the stretch-engine code are about the same (see the A-F101 profile), so M.TMP's lower total
  comes from elsewhere (open). So the `AudioWorker` threads do voice work in OFF and RESMPL, but not as time-stretch
  workers (A-F001). Consistent in direction with A-F027 (emulated instruction counts), but not directly comparable.
- **Tempo, physical-unit, one unit.** A tempo shown as 120.0 is 120.00026764904979 BPM internally.

## 2026-12-16, physical unit, round 3 (CPU per mode, loop, reverse, envelope, gate; all settings restored)

Evidence: one 1.60 unit (the owner's), driven over netdbg with the published injector and over DIN MIDI from a host
computer, output 1 recorded through an audio interface at 44.1 kHz / 24-bit. The recordings, the samples (from the
owner's project), the analysis outputs and the run scripts are not published; the capture list is
[unit-captures-2026-12-16.md](unit-captures-2026-12-16.md). Nothing was saved: every setting changed was recorded
first and set back, and the settings-file MD5 and the crash-dump partition (`reserve4`, all erased) were checked
unchanged before and after every run. Scope `physical-unit`; reviewed once by an independent reader against the
analysis outputs, not by the loop's critic. IDs start at A-F101 so they cannot collide with the emulator loop's A-F0xx.

Samples: **S1** a 2.43 s user recording (track 9), **S2** a 2.92 s (128,812-frame) pulsed synth loop (track 10,
61 % of it below −45 dBFS), **S3** a 0.233 s kick (track 2). S2 takes at volume 50; A-F101 used S1 at the project's
volume 100.

**A-F101 (unit): CPU cost of a retriggered sample per stretch mode, per 64-frame block.** `confirmed` for the
totals (physical-unit, one track, one sample)

Method: S1 on track 9 (OneShot, volume 100) retriggered every 0.5 s vs idle, 6 paired 2 s windows per mode,
`perf stat -e cycles -t` in parallel on the three audio threads (1727 `Juce ALSA` on core 1, 1732 `AudioWorkerSC3`
on core 2, 1733 `AudioWorkerSC4` on core 3; transport stopped, 120 BPM). A track has one voice
([voice triggering](../../docs/sequencer/voice-triggering.md)), so a retrigger replaces the previous voice. One block
= 1.451 ms = 1.445 M cycles at 996 MHz. Voice − idle, mean ± sd over the 6 pairs (cycles per block):

| Mode | 1727 ALSA | 1732 SC3 | 1733 SC4 | all three | range |
|---|---|---|---|---|---|
| OFF | +28.3 k | +3.1 k | +68.3 k | **+99.7 k ± 5.8 k** | 89.3 k – 107.3 k |
| RESMPL | +28.8 k | +3.3 k | +70.0 k | **+102.1 k ± 5.7 k** | 96.4 k – 111.9 k |
| M.TMP | +71.9 k | +6.6 k | +6.1 k | **+84.6 k ± 4.8 k** | 79.4 k – 93.0 k |

- OFF and RESMPL are not distinguishable at this precision (difference 2.4 k, standard error ≈ 3 k); M.TMP is about
  15 % lower than both.
- Idle baselines per block: 1727 ≈ 491 k, 1732 ≈ 198 k, 1733 ≈ 169 k cycles (≈ 34 %, 14 %, 12 % of a core). With
  track 9 set to M.TMP the idle split itself moves (1732 ≈ 189 k, 1733 ≈ 174 k).
- **Which thread carries it:** in OFF and RESMPL about two thirds of the added cycles are on `AudioWorkerSC4`; in
  M.TMP about 85 % are on the ALSA thread. The per-thread deltas also contain hand-off and wake-up overhead: ALSA
  context switches go from 2,767/s idle to ≈ 4,160–4,210/s with OFF/RESMPL voices and to 2,089/s with M.TMP; the
  profile below puts +23 k (OFF) of 1727's delta outside the audio code ranges. So "work runs on a worker thread in
  OFF/RESMPL" is `likely`, not shown.
- Profile: cpu-clock, 100 µs period, 6 s, function starts approximated by `push {…, lr}` prologues. It puts +54 k
  (OFF), +58 k (RESMPL), +56 k (M.TMP) cycles/block in the code range `0xc0000`–`0xe2fff` and about +8 k in the
  PlayerUnit range `0x15f000`–`0x16afff`. OFF/RESMPL: one function starting near `0xd7748` takes +38 k / +42 k on
  1733, plus `0xd5510`, `0xb415c`, `0x15f5cc`. M.TMP: spread over `0xd5510`, `0xd49a0`, `0xd0f58`, `0xb415c`,
  `0xc65e0`, `0xcf810` on 1727. None of these is identified yet (the Scratch render `0xe0d10` itself does not stand out).
- Per-block busy time from a 20 µs cpu-clock profile of one thread over 3 s (sampling inflates times by roughly
  10–40 %): 1733 in OFF, idle p50/p95/p99 220/260/280 µs → voice 300/360/380 µs; RESMPL voice p50 300, p99 480 µs;
  1727 in M.TMP, idle p50/p99 640/760 µs → voice 740/920 µs.
- Limits: the unit's perf (3.0.101) counts only cycles (the instruction counter reads 0), so these numbers cannot be
  compared with the emulator's instruction counts; voice − idle also contains MIDI handling and metering; one track,
  one sample. Refines A-F012, which saw no difference with a short snare in 10 s windows. Bears on A-H005.

**A-F102 (unit): LOOP wraps at the sample end to LOOP START with no level change.** `confirmed` (physical-unit,
one sample) — A-H007

S2 with LOOP ON (CC 15), OneShot. Landmarks found by normalised cross-correlation of 4,096-frame source chunks with
the take:

- loop start 0: passes repeat every 128,803–128,804 recorder samples = 128,812 at the unit's clock (recorder
  −68 ppm); gain per pass 0.556 / 0.556 / 0.556;
- LOOP START 64,406 (CC 22 = 64, so CC 22 value v → v/128 × length): the first pass plays the whole sample, then
  [64,406, 128,812) repeats every 64,401–64,402 recorder samples (= 64,406).

No gap, overlap or level step at the wrap was seen at this resolution; a sample-accurate crossfade test is not done.

**A-F103 (unit): REVERSE plays from the sample end towards the start.** `confirmed` that it plays reversed;
the timing `likely` (physical-unit) — A-H008

S2 with REVERSE ON (PLAYBACK page): the screen then showed START 128812 and LOOP START 128812, and the take matches
the time-reversed source (normalised correlation above 0.9 at two landmarks). The two reversed landmarks are
55,544 recorder samples apart where the source spacing is 55,594 (50 short); the forward takes' landmarks are
26–30 samples long over a similar span. Neither offset is explained (`guess`: the 4,096-frame template locks to
different sub-features in a pulsed sample). Loop with reverse not tested.

**A-F104 (unit): attack and release are linear in amplitude; attack and release take the same time for the same
value.** `likely` (physical-unit) — A-H009

CC 27/28/29 on the track's channel set ATTACK/HOLD/RELEASE (the screen shows the CC value, 0–127; HOLD 127 = INF).
Gain = 5 ms-smoothed envelope of each take ÷ the reference hit (attack 0, hold INF, release 0), S2. Times are linear
fits through the measured points; the capture shows the first 2 s after the note.

| Setting | Measured gain | Fitted time |
|---|---|---|
| attack 32 | 0.33 at 0.1 s, 0.67 at 0.2 s, 1.00 at 0.3 s | 0.30 s to full |
| attack 64 | 0.09, 0.18, 0.44, 0.66, 0.92, 1.01 at 0.1, 0.2, 0.5, 0.75, 1.0, 1.25 s | ≈ 1.1 s |
| attack 96 | 0.22, 0.45, 0.66, 0.89 at 0.5, 1.0, 1.5, 2.0 s | ≈ 2.25 s (extrapolated past 2 s) |
| attack 127 | 0.06, 0.13, 0.19, 0.25 at 0.5, 1.0, 1.5, 2.0 s | ≈ 8 s (extrapolated far past 2 s) |
| hold 32, release 0 | 1.00 at 0.25 s, 0.76 at 0.30 s, 0.01 at 0.35 s | hold ≈ 0.30 s |
| hold 32, release 32 | 0.84, 0.66, 0.34 at 0.35, 0.4, 0.5 s; 0.01 at 0.75 s | release ≈ 0.30 s |
| hold 32, release 64 | 0.82, 0.60, 0.39, 0.15 at 0.5, 0.75, 1.0, 1.25 s | release ≈ 1.1 s |
| hold 32, release 96 | 0.91, 0.67, 0.47, 0.25 at 0.5, 1.0, 1.5, 2.0 s | release ≈ 2.25 s (ends ≈ 2.55 s, extrapolated) |
| attack 32, hold 64, release 64 | attack as above; 1.03 at 1.0 s, 0.89 at 1.25 s, 0.67 at 1.5 s, 0.22 at 2.0 s | release starts ≈ 1.13 s |

- Each ramp is a straight line in amplitude within ±0.03 at the track's default curve setting.
- Attack and release give the same time for the same value (32 → 0.30 s, 64 → ≈ 1.1 s, 96 → ≈ 2.25 s); hold 32 also
  gave 0.30 s. The table is not linear in the value.
- Hold was measured only at 32, so whether hold uses the same table is a `guess`. With attack 32 and hold 64 the
  release started at ≈ 1.13 s. That fits "hold counts from the note start and hold 64 = 1.1 s" or "hold starts after
  the attack and hold 64 ≈ 0.83 s" equally well; not decided.
- Not measured: curve settings other than the default, values between the four points.

**A-F105 (unit): in GATE mode note-off starts the release, and a held note is not cut by the hold.** `likely`
(physical-unit, one take each) — A-H009

S3 on track 2 as in the project (PITCH −24.0, GATE, attack 0, hold 12, release 35):

- note held 1.5 s: the whole sample plays at quarter speed (0.93 s), decaying smoothly below −55 dBFS at 0.84 s,
  with no cut at hold 12 (which by A-F104 would be well under 0.3 s) and no click at the sample end;
- note held 0.105 s: identical to the held take (gain 1.00) until note-off, then the gain falls about linearly to 0
  at ≈ 0.50 s, so release 35 ≈ 0.38 s, between the 32 and 64 points of A-F104.

**A-F106 (unit): halving the track volume from 50 to 25 lowers the output 12.0 dB.** `confirmed` for that ratio;
a square law `guess` (physical-unit) — A-H010

S2, volume 50 → 25 (set with CC 7; the screen showed the CC value). One ratio, consistent with gain ∝ volume²
but also with other laws that give 4 × between 25 and 50; volume 100 clipped the recorder input, so the top of the
range was not measured.

**A-F107 (unit): CC 0 with the transport stopped did not move the SCENE display.** Inconclusive (physical-unit)
— A-H017

CC 0 value 1 on channel 1, and on channel 10, with the transport stopped: SCENE stayed 01 on screen, and a sounding
S2 voice was unchanged (gain 1.00 vs the reference). CC 32 value v selects pattern v + 1 on this unit, so CC 0 value 1
should have meant scene 02 by analogy, but that was not checked; CC 0 = 2, a playing transport and whether scene 02
holds different settings were not tried. The scene crossfade on the voice (A-H017) was **not captured**.

## 2026-12-16, physical unit, round 4 (LFO, scene switch, hold; all settings restored)

Evidence and rules as in round 3 above: the same unit and app process (not rebooted in between), output 1 recorded
at 44.1 kHz / 24-bit. The capture list is
[unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-4-lfo-scene-switch-hold). Nothing was saved. The
LFO page was set back to its original values (DESTINATION NONE, SHAPE SINE, SPEED 21, DEPTH 63, PHASE OFFSET 0) and
checked on screen. The temporary scene 02 was deleted and the SCENE MANAGER then showed only scene 01. The
settings-file MD5 and `reserve4` were unchanged after every run. Scope `physical-unit`; reviewed once by an
independent reader against the analysis outputs, not by the loop's critic.

All LFO takes use S2 on track 10 at volume 32 with LOOP ON (whole sample) and the LFO set to DESTINATION MIXER
VOLUME, SYNC off, SETTING "Mode: Trigger", PHASE OFFSET 0. The reference take has DEPTH 0. Gain g(t) is the 10 ms RMS
of the take divided by the reference's, with the loop's own period (128,803.5 recorder samples) used to extend the
reference. Points where the reference is below −40 dBFS are skipped. The LFO value is then
s(t) = (32·√g − 32) / (2 · DEPTH), which assumes gain ∝ volume² (A-F106) and a swing of ±2 × DEPTH volume steps
(A-F109). With DEPTH +12, s should run from −1 to +1.

**A-F108 (unit): LFO SPEED sets the period, not the rate. From SPEED 24 up the period is T ≈ ((SPEED + 1) / 32)² s,
and the LFO starts at phase 0 on each note in Trigger mode.** `confirmed` for the measured points; the formula is
a `likely` fit (physical-unit, one take per point) — A-H012

- **MIDI:** CC 60 on the track's channel sets SPEED one to one (CC 60 = 64 showed SPEED 64). CC 61 sets
  DEPTH = value − 64 (32 → −32, 64 → 0, 76 → +12, 88 → +24, 127 → +63, all read on screen).
- **Period:** global sine fit to s(t) (log grid from 0.03 to 200 s, then refined). Fit amplitude 0.99–1.00 and
  residual RMS ≤ 0.05 from SPEED 16 up.

| SPEED | 0 | 8 | 16 | 24 | 32 | 40 | 48 | 56 | 64 | 80 | 96 | 112 | 127 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| period (s) | 0.0625 | 0.1257 | 0.3155 | 0.6317 | 1.0743 | 1.6433 | 2.3402 | 3.1626 | 4.1079 | 6.3913 | 9.1678 | 12.4585 | 15.9932 |
| ((SPEED+1)/32)² | 0.001 | 0.079 | 0.282 | 0.610 | 1.063 | 1.642 | 2.345 | 3.173 | 4.126 | 6.407 | 9.188 | 12.47 | 16.00 |

- **Fit:** from SPEED 24 up the formula is within 3.5 % (24: −3.4 %; 32: −1.0 %; 40 to 127: within 0.5 %). Below 24 it fails.
  SPEED 0 is 16.00 Hz; there the fit amplitude is 0.89 because the 10 ms window smooths the 62.5 ms cycle. The
  firmware's `speedRemap` (`0x134fc4`, A-H012) is not read, so whether the law is a table or a formula is open.
- **Phase:** the fitted sine phase is 0–2° from SPEED 24 up. s starts at 0 and rises, so the volume first goes
  up. The faster speeds show +17°, +9°, +5°, +2°, +1° (SPEED 0, 8, 16, 24, 32), which fits a constant lag of
  ≈ 3 ms (about two 64-frame blocks) between the note and the LFO start, or the analysis window; not separated. Free-running (non-Trigger) modes and PHASE OFFSET were not tried.

**A-F109 (unit): on DESTINATION MIXER VOLUME, at track volume 32, the LFO swings the volume by ±2 × DEPTH steps,
clipped at volume 0. A negative DEPTH inverts it.** `likely` given A-F106's square law (physical-unit; one track
volume) — A-H012, A-H010

- **DEPTH +24 at volume 32, SINE:** the gain peaked at 6.24–6.26 (SPEED 64 and 80). That is (80/32)² = 6.25, i.e.
  volume 32 + 48. Through the trough the voice was silent (gain ≤ 0.01), i.e. volume 32 − 48 clipped at 0. A ±24 swing would give peak 3.06 and trough 0.06.
- **DEPTH −24:** the same shape with the opposite sign: the gain falls first, to silence, then reaches 6.1–6.25.
- **DEPTH +12:** the sine fits give amplitude 0.99–1.00 under the same two assumptions (±2 × DEPTH and gain ∝
  volume²). That is not independent support for the square law: the model was built from both. What it does
  show is that DEPTH 12 and DEPTH 24 give the same factor 2. The silent trough at DEPTH 24 needs a swing of more
  than 32 steps whatever the gain law.
- **Caveats:** the DEPTH ±24 takes are the first attempt (`lfo_old`), in which the looping voice ran over from
  one take into the next. Their peaks reach −1.3…0.0 dBFS, and the predicted 6.25 peak is exactly full scale, so
  the flat 6.24 run in the SPEED 80 take may be clipping or a step limit.
- Not measured: other destinations (pitch, FX, MIDI), the top clip (volume 127), and whether the swing scales with
  the track volume (±DEPTH × volume/16 fits equally) or is a fixed number of steps.

**A-F110 (unit): the seven LFO shapes, at SPEED 32 on volume.** `likely` (physical-unit, one take each) — A-H012

DEPTH +12, period 1.0743 s from A-F108. Each take's s(t) was compared with ideal shapes (2 ms data for edge times).

| SHAPE | Best ideal shape (RMS error) | Details |
|---|---|---|
| SINE | sine starting at 0, rising (0.023) | the next best, triangle, gives 0.152 |
| TRIANGLE | triangle starting at 0, rising (0.029) | |
| SAW | saw falling, starting at +1 (0.149) | larger error from the smoothed edge; volume falls through each cycle |
| SQUARE | +1 for the first half, −1 for the second (0.182) | falls at 0.537, 1.612, 3.757, 4.833 s; rises at 1.070, 2.147, 3.221, 4.296 s |
| PULSE25 | +1 for the first 25 % (0.169) | falls at 0.273, 1.343, 3.492, 4.562 s |
| PULSE12 | +1 for the first 12.5 % (0.165) | falls at 0.142, 1.205, 3.356, 4.432 s |
| RANDOM | no ideal shape fits (best: saw, 0.854); read as sample and hold (`guess`) | period medians +0.666, +0.874, −0.500, −0.458, +0.875; spread within a period ≤ 0.015 |

- Edges at 2.52–2.53 s in the square and pulse takes are artefacts. S2 is near-silent from 2.1 to 2.9 s, so g is
  interpolated there.
- The code names `UpSawtoothWave` (A-H012), but on volume the SAW shape falls. Whether the sign is flipped at the
  destination or the shape list maps SAW to a down-saw is not known.
- RANDOM: steps were found at 1.008 and 1.397 s but none at the 1.074 s period boundary, so it is not shown
  that the level changes on period edges. Period 2 has only 25 points and period 5 none (quiet part of S2);
  periods 1 and 4 have nearly the same level. The levels' distribution was not studied.

**A-F111 (unit): with the transport stopped, a sounding looped voice was cut around a scene switch.** `guess`
that the switch cut it: one of two takes matches the switch's timing (physical-unit) — A-H017

- **Setup:** a temporary scene 02, copied from scene 01 in the SCENE MANAGER (S-F064), with track 10 volume 56
  there (scene 01: 32). LOOP ON in both. The scene was switched by CC 0 then CC 32 on channel 1 (S-F064):
  scene 02 1.57 s after the note (host send time), back to scene 01 2.0 s later.
- **What happened:** in both takes the voice stopped abruptly, with no fade: in take 1 the last 1 ms gain
  windows run ≈ 1.0 → 0.42 → 0.21 → silence; in take 2 they run 0.43, 0.82, 1.16, 1.22, 1.30, then silence. It
  was not restarted by the switch back to scene 01. In the last ≈ 34 ms before the cut the 1 ms gains were mostly
  0.8–1.3 (outliers 0.4–1.4, several at near-silent points of S2), with no move towards scene 02's
  (56/32)² = 3.06.
- **Timing:** in take 2 the cut came 1.560 s after the voice's onset, 10 ms before the switch's send time measured
  from the note. In take 1 it came 1.130 s after the onset, 0.44 s before that point. Take 1 is not explained
  (`guess`: the note started late after the scene switches made just before the take).
- The voice was cut at (take 2) or before (take 1) the switch, so no part of it sounded under scene 02, and
  whether a crossfade would follow could not be seen. Not tried: switching while the transport plays, a voice
  started by the sequencer, a non-looped voice.

**A-F112 (unit): HOLD does not start after the attack; it runs from the start of the note.** `likely`
(physical-unit, one take each); hold 64 ≈ 1.1 s follows from it as a `likely` reading of one A-F104 take — A-H009

- **Takes:** S2 at volume 32, release 0, hold 32. With attack 0 the sound ends (last sample above −50 dBFS)
  0.308 s after the onset. With attack 32 it ends at 0.300 s. A 0.30 s attack before the hold would have moved
  the end to ≈ 0.60 s. The 8 ms difference is about what late onset detection on a ramp from silence gives.
- Attack 32 and hold 32 are both 0.30 s, so this take cannot tell "hold includes the attack" from "release starts
  at the later of attack end and hold end"; it rules out only "hold starts after the attack".
- **What this decides in A-F104:** the attack 32 + hold 64 take, whose release started at ≈ 1.13 s, is then read as
  "hold 64 = 1.1 s from note start", the same time as attack and release 64. That supports one time table for all
  three stages (A-F104's hold was measured only at 32).
- With attack 32 and hold 32 the release starts as the attack reaches full level.

## 2026-12-16, physical unit, round 5 (scene switch while playing, LFO sync, modes and destinations; all settings restored)

Evidence and rules as in rounds 3 and 4 above: the same unit and app process (pid unchanged, not rebooted), output 1
recorded at 44.1 kHz / 24-bit, MIDI into the DIN input, the panel and screen through the RAM-only injector. Capture
list: [unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-5-scene-switch-while-playing-lfo-sync-modes-and-destinations).
Nothing was saved. Afterwards the panel's LED frame was byte-identical to the frame read before the session, the
SCENE MANAGER showed only scene 01 (patterns 1 and 2), the LFO page was back to NONE / SINE / SPEED 21 / DEPTH 63 /
PHASE OFFSET 0 / Trigger / SYNC off, and the settings-file MD5 and `reserve4` were unchanged before and after every
run. No file on the unit's storage changed in the session window (checked against the unit's clock). Scope
`physical-unit`; reviewed once by an independent reader against the analysis outputs, not by the loop's critic.

S2 is the pulsed synth loop on track 10 (128,812 frames), at volume 32 unless stated. "Gain" is the ratio of
10 ms RMS envelopes, take ÷ a depth-0 reference with the same note timing (onsets aligned, the reference extended
with the loop period where needed). As in A-F108, the LFO value on volume is s = (V·√g − V) / (2 · DEPTH) for
track volume V.

**A-F113 (unit): with the transport running, a scene switch (CC 0 + CC 32) also cuts a MIDI-started looped voice
abruptly. The cut comes about 40–50 ms later than with the transport stopped. CC 32 alone does not cut it.**
`likely` (physical-unit; 2 takes playing, 2 stopped, 2 controls) — A-H017

- **Setup:** temporary scene 02 (SCENE MANAGER copy of scene 01, S-F064) with track 10 at volume 56 (scene 01: 32),
  LOOP ON in both, empty pattern 16 playing at 120 BPM (PLAY by injector). Note 9 (track 10), then CC 0 = 1 +
  CC 32 = 15 (scene 02, pattern 16) 1.58–1.59 s later (host send times), and back 2.0 s after that.
- **Playing (2 takes):** the last sample above −50 dBFS came 1.6227 s after the onset in both takes; the switch was
  sent 1.5805 and 1.5904 s after the note, so the cut is about 33–42 ms after the send. S2 is a train of pulses
  8–11 ms apart that each decay below −50 dBFS within about 2 ms, so an end time is only good to about ±8 ms (at
  −66 dBFS the two takes end at 1.6275 and 1.6239 s). Whether the switch waits for the 1/16 grid is not shown: the
  unit's MIDI Start came 0.4948 and 0.4873 s before the note, so a fixed grid point would differ by ≈ 7.5 ms
  between the takes, which the end times can neither confirm nor exclude.
- **Stopped (2 new takes):** the voice ended 1.5773 and 1.5772 s after onset (−50 dBFS), about 8 and 11 ms
  (±≈ 8 ms) before the send time measured from the note. Round 4's take 2 (10 ms before) agrees. Round 4's take 1 (0.44 s early) did not recur in
  these 4 takes; it stays unexplained, most likely a late note in that take (`guess`).
- **Shape:** aligned to the no-switch control by cross-correlation (normalised 0.94–1.00), the 1 ms gains stay
  0.9–1.1 up to the last S2 pulse before the end, then silence. There is no fade longer than about one S2 pulse
  spacing (≈ 9 ms), and no move towards scene 02's (56/32)² = 3.06 before the cut.
- **Controls (transport running):** CC 32 = 15 alone (the same pattern again, no CC 0) at the same moment did not
  cut the voice, and neither did a take with no switch. The voice ran on through LOOP OFF at the end.
- Not separated: whether the cut belongs to the scene change itself or to the pattern restart that comes with it,
  for a MIDI-started voice. For a sequenced voice see S-F066.

**A-F114 (unit): with SYNC on, SPEED is a length in sixteenth notes. CC 60 picks from a list running 1/2, 1, 2,
3, 4, 8, 12, 16, 32, 48, 64 and 128 (values read), and the period is that many 16ths at the project tempo.**
`confirmed` for the four timed values; the list between the read values `guess` — A-H012

- **Screen, CC 60 → SPEED shown, SYNC on:** 0 and 8 → 1/2; 16 → 1; 24 → 2; 32 and 40 → 3; 48 → 4; 56 → 8; 64 and
  72 → 12; 80 → 16; 88 → 32; 96 and 104 → 48; 112 → 64; 120 and 127 → 128. Those are 12 distinct values over 17
  reads. The steps are uneven (no 6, 24 or 96 seen between their neighbours), so the full list is not known;
  if it has 15 entries of about 8.5 CC each (1/2, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128), the reads
  fit it (`guess`).
- **Periods at 120 BPM (sine fit of s(t), transport stopped, DEPTH +12):** 1 → 0.1250 s, 2 → 0.2500 s,
  4 → 0.4999 s, 16 → 2.0004 s, i.e. N × 0.125 s. Fit amplitude 0.96–1.00 and phase +1 to +12° from the note: the
  larger values are at the fastest rates, as in A-F108.
- **Transport running (pattern 16, empty), SYNC 4, notes 0.57 and 0.76 s after PLAY (0.19 s apart, not a multiple
  of 0.5 s):** period 0.4996 / 0.5001 s and phase +2° / +5° from the note in both. So in Trigger mode a synced LFO
  still starts at the note, not on the beat grid.
- **SYNC toggle:** SPEED 32 (free) showed "3" with SYNC on, and SPEED 21 showed "2". A synced CC 60 = 24 ("2")
  showed SPEED 23 once SYNC was turned off again. So the stored value is converted, not kept (`likely`).

**A-F115 (unit): SETTING › Mode is Trigger, Free or Sample & Hold, and SETTING › Trigger On is Full or Full & Half.
Free runs on through new notes; Trigger restarts the LFO on a new note; Sample & Hold holds one value for each
note.** `likely` (physical-unit, one take per mode, SPEED 32, DEPTH +12, a second note 1.61–1.62 s after the
first while the looped voice still sounded) — A-H012

- **Free:** fitted with the known period (1.0743 s), the phase measured from the first note is 113° before the
  second note and 113° after it (fit amplitude 1.00 both). It does not start at 0 on a note.
- **Trigger:** first note phase 2° (as A-F108). After the second note, the sine is restarted but sits at 51°
  measured from that note's sound onset (s = +0.77 there, peaking 0.12 s later). A restart exactly at the onset
  would give 0°, a free run 184°. The 0.15 s lead is not explained (one take): the LFO might restart at the MIDI
  note while the retriggered sound starts later, but the measured onset came only 13 ms later than the MIDI spacing
  predicts.
- **Sample & Hold:** the gain is constant through each note: 1.13 for the first (vol 34.0, s = +0.08) and 0.19 for
  the second (vol 13.9, s = −0.75). Two values cannot show whether the held value is the free LFO sampled at the
  note or a random value.
- **Trigger On** (Full / Full & Half) matches the sequencer's FULL and HALF trigger types (`guess`); not tested.

**A-F116 (unit): on MIXER VOLUME the LFO swing is a fixed ±2 × DEPTH volume steps, whatever the track volume.**
`likely` (physical-unit; volumes 16, 32, 48; one take each; uses A-F106's square law) — A-H012; settles A-F109's
open point

- DEPTH +8, SPEED 64. **Volume 48:** gain runs from 0.444 to 1.778, i.e. volume 32 → 64 = 48 ± 16 (s = −1.00 …
  +1.00). A swing scaled with the volume (±24) would give 0.25 … 2.25. **Volume 16:** the peak is s = +1.00
  (volume 32 = 16 + 16; a scaled swing would give 24, s = +0.5), and the trough is near silence
  (s ≈ −0.94, volume clipped at 0). With round 4's volume 32 (±2 × DEPTH), three volumes agree.
- The volume-48 trace moves in steps of 1/16 of s (one volume step).

**A-F117 (unit): on MIXER PAN the LFO swings the pan by ±DEPTH steps, and output 1 follows a balance law: full level
from centre to hard left, and (64 − p)/64 of it at p steps to the right.** `likely` (physical-unit; output 1 only;
DEPTH +12, −12, +63; one take each) — A-H012

- **DEPTH +12:** output 1's gain falls from 1.000 to 0.8125 (= 52/64) in the first half-cycle and stays at
  1.000 through the second (single 10 ms outliers aside). With the sign of A-F108, a rising LFO moves the pan right. The gain moves in
  steps of 1/64.
- **DEPTH −12:** the same, half a cycle later. **DEPTH +63:** the gain falls to ≈ 0.004–0.009 in the first trough (the
  second is mostly below the analysis threshold); 1/64 = 0.016 is the prediction at 63 steps right, so the floor
  is a little lower than the law gives.
- Output 2 was not recorded, so the right side's law is inferred by symmetry only (`guess`).

**A-F118 (unit): on PLAYBACK PITCH the LFO swings the pitch by ±DEPTH × 3/8 semitone, i.e. ±24 semitones at full
depth.** `likely` (physical-unit; DEPTH 2 and 12 tracked cleanly, 63 partly; one take each) — A-H012

- Local playback rate found by matching 46 ms chunks of the take against the source resampled over a grid of
  rates (0.1-semitone steps), every 50 ms. SPEED 64 (4.11 s).
- **DEPTH 12:** peak +4.5 semitones in the one clean chunk near it (0.90 s after the note, normalised correlation
  ≥ 0.95; the neighbouring chunks match poorly), troughs −4.4 … −4.6 (2.85–3.25 s and 7.0–7.25 s, correlation
  ≥ 0.95). Readings of ±5.1 in the first chunk after a gap are disregarded. **DEPTH 2:** +0.7 and −0.7 … −0.9 (prediction ±0.75). **DEPTH 63:** the
  second trough reads −20 to −25.5 (correlation ≥ 0.95; prediction −23.6); the high half and the first trough were
  not tracked reliably at these rates (correlation < 0.6, or implausible values).
- The pitch rises first for positive DEPTH, like the volume. Whether the swing is continuous or in 1/8-semitone
  (or cent) steps is not resolved by a 0.1-semitone grid.

**A-F119 (unit): REVERSE on a trimmed sample mirrors the region on screen, and in one take it played almost nothing.**
`confirmed` for the screen values; the near-silence `likely` (one take, three notes), its cause open — A-H008

- S1 on track 9 (START 30,426, LOOP START 31,348, LENGTH 33,486; volume 50). With REVERSE ON the screen showed
  START 63,912 (= START + LENGTH), LOOP START 62,990 (= 63,912 − 922, the same distance from the start as before)
  and LENGTH 33,486. Turning REVERSE off restored the first values.
- **Almost no sound reversed:** the same three notes that gave peaks of −9.7 dBFS with REVERSE off gave only a
  faint blip at each note with it on (peaks −62.4, −62.4 and −61.9 dBFS, about 0.12 s after where the forward
  onsets fall; peak between notes −66.3 dBFS, median −81 dBFS), about 52 dB down. S2, untrimmed (START at the sample end), did play reversed (A-F103).
  Not separated: the trimmed region, the reversed start at START + LENGTH, or something else about this track.
- A-F103's 50-sample landmark offset could therefore not be re-tested on S1 (its region is also a periodic
  decaying tone, which makes chunk landmarks ambiguous). A-F103 stays open; a sample with distinct, non-periodic
  landmarks, untrimmed, is needed.

## 2026-12-16, physical unit, round 6 (pan on both outputs, reverse retests, Trigger restart, SYNC list; all settings restored)

Evidence and rules as in the rounds above, with three differences: the unit was **power-cycled** before this round
(a new app process), **both outputs** were recorded (file channel 1 = output 1 / L, channel 2 = output 2 / R; a
hard-panned check gave about 60 dB between them), and the interface inputs were switched to line level with a
lower gain, so absolute levels do not compare with rounds 3–5 (track volume 100 now peaks near −6 dBFS). Capture
list: [unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-6-pan-on-both-outputs-reverse-retests-trigger-restart-sync-list).
Nothing was saved; every changed value was set back and checked on screen; the settings-file MD5 and `reserve4` were
unchanged before and after every run. Scope `physical-unit`; reviewed once by an independent reader against the
analysis outputs, not by the loop's critic.

**Steady test signal.** Most takes in this round use a short sustained loop instead of a decaying hit: track 9
(S1) with LENGTH cut from 33,486 to 2,138 frames, LOOP ON and HOLD INF gives a 1,216-frame loop at about
−10.7 dBFS on output 1. Levels are RMS over exactly one loop period, so the loop's own waveform cancels out; over
the takes the level is steady to about ±0.1 dB.

**A-F120 (unit): MIXER PAN is a balance law on both outputs. At p steps right of centre the left output falls to
(64 − p)/64 while the right stays at full level, and the mirror image holds to the left. CC 10 = 127 is a full
right (left silent). The LFO on pan swings ±DEPTH steps on both outputs.** `likely` (physical-unit; one static
sweep, six LFO takes) — A-H012; completes A-F117

- **Static, CC 10 = v (track channel), steady loop:** for v < 64 the left output stays at 1.000 and the right is
  v/64 (v = 0 gives ≈ 0.001–0.003, still settling in the measuring window); at v = 64 (C) both are 1.000; for 64 < v < 127 the right stays
  at 1.000 and the left is (128 − v)/64. At v = 127 the left is 0.0002, not 1/64: the last value is treated as
  full right. So centre is full level on both sides (no −3 dB centre).
- **LFO, MIXER PAN, SINE, SPEED 64, Trigger** (pan position read from the L/R ratio): DEPTH +12 → ±12 steps, −12 →
  ±12 (mirror), +32 → ±33, +63 → ±64 (both outputs reach ≈ 0 at the extremes), −63 → ±63. Positive DEPTH moves the
  pan right first (the left output falls first), as in A-F117. Sine fit phase +1.1°, residual below 0.5 step;
  the pan moves in whole 1/64 steps on both sides.
- That positive depths read one step wider at +32 and +63 (and none at +12) fits a 64/63 scale on the positive
  side (`guess`).

**A-F121 (unit): REVERSE on an untrimmed sample plays the reversed region with no offset: over a 6,144-frame span,
forward and reversed landmark spacings both match the source to within 0.1 sample. A-F103's 50-sample shortfall
does not recur.** `likely`
(physical-unit; one sample, three hits per take) — A-H008; resolves A-F103's open point

- S4 on track 1 (a mono snare, 16,439 frames, START 0, LOOP START 0, LENGTH 16,439, HOLD INF), three notes per take.
  1,024-frame chunks of the source (or the reversed source) every 512 frames are located in each hit by
  normalised cross-correlation with a sub-sample peak.
- **Forward:** 13 landmarks over 6,144 source frames; after taking out the recorder clock (≈ −68 ppm), the span in
  the take is 0.03–0.07 sample longer than in the source, residual sd 0.01 sample.
- **REVERSE ON** (the screen showed START 16,439, LOOP START 16,439, LENGTH 16,439): 13 landmarks from the reversed
  region, span −0.05 … 0.00 sample against the source, residual sd 0.01, correlation ≥ 0.975.
- So with a non-periodic sample there is no offset over that span (a steady rate error would show as ≈ 5 samples;
  a one-off jump outside the 6,144 frames measured is not excluded). A-F103's 50 samples (and its forward 26–30) most likely came
  from the template locking onto different pulses of S2 (`likely`; S2 was not re-run).
- **START moved while reversed:** START stepped in to 13,619 (20 detents) still played reversed at full level
  (its landmarks also matched with no offset). Moving START dragged LOOP START along to 13,619, and moving START back did not
  return it (LOOP START read 2,820 = 16,439 − 13,619, the mirrored position, after REVERSE was turned off); it was set back by hand.

**A-F122 (unit): A-F119's near-silent reverse is the amp envelope: with HOLD 0 and RELEASE 24 the voice ends after
about 0.2 s, before the reversed region (a decaying tone played backwards) gets loud. With HOLD INF the same
reversed region plays at full level.** `likely` (physical-unit; one take each) — A-H008, A-H009; explains A-F119

- S1 on track 9 as in A-F119 except at volume 100 (START 30,426, LOOP START 31,348, LENGTH 33,486, HOLD 0, RELEASE 24), volume 100.
  REVERSE ON again showed START 63,912, LOOP START 62,990, LENGTH 33,486 (as A-F119).
- **Forward:** peak −6.8 dBFS, the voice ends after about 0.2 s (50 ms windows −12, −16, −24, −39 dB, then floor).
- **Reversed, HOLD 0:** peak −60.7 dBFS on both outputs, A-F119 reproduced.
- **Reversed, HOLD INF (CC 28 = 127):** peak −6.3 dBFS; the level rises over about 0.7 s (the forward decay played
  backwards) and stops at the region end. So the reversed voice reads the region correctly; it was simply
  enveloped away.

**A-F123 (unit): in Trigger mode the LFO restarts within a few ms of the new note's sound onset, on pan and on volume,
for notes 0.48–2.44 s apart. A-F115's 0.15 s lead did not recur in 27 notes.** `likely` (physical-unit; three
takes) — A-H012; revises A-F115's Trigger point

- Steady loop on track 9 (as above), SINE, SPEED 32 (T = 1.0743 s), PHASE OFFSET 0, Trigger, Trigger On Full; notes
  on MIDI, LOOP ON during the take. Each note's sound onset is where the voice's first 1,500 samples reappear in the
  take (normalised correlation > 0.97); a sine with the known period is fitted between one onset + 30 ms and the
  next − 30 ms, and its upward zero crossing is compared with the onset.
- **MIXER PAN, DEPTH +32 (two takes, 18 notes; gaps 1.2–1.6 s and 0.48–2.39 s):** zero crossing 0.2–0.6 ms before
  the onset in every note, amplitude 32.53–32.55 steps, residual 0.19–0.21 steps.
- **MIXER VOLUME, track volume 100, DEPTH +12 (one take, 9 notes, gaps 0.53–2.44 s):** zero crossing −2.6 … +4.4 ms
  from the onset (phase 359–1°), fitted amplitude 1.08–1.16 (in units of 2 × DEPTH volume steps), residual ≈ 0.08. The 8–16 % excess over
  A-F116's ±2 × DEPTH is not explained; the read-back extrapolates A-F106's square law (measured between volumes
  25 and 50) to volume 100, which may account for it (`guess`). The timing does not depend on it.
- A-F115 (one take, S2 on track 10, two notes, volume) saw the restarted sine at 51° at the second note's sound.
  What made that take differ is not known; the sample, track and analysis (alignment to a reference take) were
  different there.
- **A late first note:** in the first pan take the first note sounded 240 ms later, relative to its MIDI send, than
  notes 2–9 (which agree within ±2 ms); in the volume take 31 ms; in the second pan take it was on time. Each late
  one was the first note after settings were changed. Not followed up (`guess` that it is a one-off delay after
  edits, not part of the LFO).

**A-F124 (unit): with SYNC on, CC 60 picks one of exactly 12 SPEED values, index = ⌊CC × 12 / 128⌋: 1/2, 1, 2, 3, 4,
8, 12, 16, 32, 48, 64, 128 sixteenths.** `confirmed` (all 128 CC values read on screen) — A-H012; completes A-F114

| CC 60 | 0–10 | 11–21 | 22–31 | 32–42 | 43–53 | 54–63 | 64–74 | 75–85 | 86–95 | 96–106 | 107–117 | 118–127 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SPEED | 1/2 | 1 | 2 | 3 | 4 | 8 | 12 | 16 | 32 | 48 | 64 | 128 |

- The field was read from the screen's framebuffer after each CC (identical crops grouped). The boundaries are
  exactly ⌊v·12/128⌋, and all 17 of A-F114's reads agree. There are no 6, 24 or 96 entries: A-F114's 15-entry
  guess is wrong.
- **Toggling SYNC** converts the stored value with a different rule from CC input: free 32 → 3 and free 21 → 2
  (A-F114) differ from CC input (⌊v·12/128⌋ would give 1 for 21); back to free, index 2 → 23 (A-F114) and index 1 →
  12 (this round). `likely` that the toggle uses its own rounding; the constants are a `guess`: round(v·11/127) /
  round(k·127/11) fit, and so do round(v·12/128) / round(k·128/11) (two points each way).

**A-F125 (unit): on MIXER VOLUME the LFO clamps at volume 127: at track volume 100 with DEPTH +32 the volume rises
to 127 and stays there while the sine is above it, and falls to ≈ 35–36 (100 − 64 = 36) at the trough.** `likely`
(physical-unit; one take) — A-H012; settles A-F109's open top-clip point

- SPEED 64, steady loop, against a DEPTH-0 take at the same volume. Read back with A-F106's square law the volume
  runs 35.0 … 126.7; the top is flat (power ratio 1.6057–1.6064, where volume 127 would give 1.6129) for about 1.5 s
  per cycle, which is how long a ±64 sine around 100 stays above 127 (1.48 s). No wrap or fold-back. The flat top is direct; that it sits at
  exactly 127 rests on A-F106's square law extrapolated to volume 127.

**A-F126 (unit): the LFO on AMP ENVELOPE › VELOCITY made no level change, but neither did the MIDI note velocity
on this track, so the test is inconclusive.** `likely` for the observations; the meaning open — A-H009, A-H012

- Steady loop on track 9, DEPTH −32, SPEED 64, 20 notes 0.43 s apart against a DEPTH-0 take: each note's level is
  1.002–1.007 of the reference just after the onset and 0.9995–0.9997 before the next note.
- Control: eight notes with velocity 100 and 40 alternating, each measured from its own onset, gave the same
  level (0.9998–1.0001). So note velocity does not scale this voice in this setup (the track's VELOCITY was 127;
  whether that is the reason was not tested), and the LFO cannot be seen through it.

## 2026-12-16, loop cycles A-H005, A-H016 and A-H006 (worker/critic, emulation only)

Three cycles of the worker/critic loop, each critic-confirmed with the integrity check passed. Evidence: the loop's
experiment folders (not published). "Static" = from the code; "emulated" = the 1.60 routines in the rig.

**A-F032 (confirmed, static): "TimeStretch is Not Ready" = the sample reader has no source.** One reference to the
string, in `0x167710` (called only from render `0x167c00`). Predicate: `PU+0xf4 != 0` and (Scratch `+4` == 0 or reader
slot 4 `0xc1b48` returns 0, i.e. reader `+0xc` == 0), via `0xdef54`. Reader `+0xc` is set by the ctors, cleared on entry
to open `0xc1810` and set on success, cleared by close `0xc1710` (posted to a loader thread via `0xbee5c`). Scratch `+4`
follows `PU+0xf4` through every writer found, so that half looks unreachable. Not a worker signal, not a try-lock (no
lock on the path; 0 lock calls in 16 emulated renders). Open: which thread calls open.

**A-F033 (confirmed, emulated): a not-ready block is exact zeros and holds the voice for one block.** Forced by
clearing reader `+0xc`. Both channels 0.0 for the whole block (render's zero prefill through the amplifier). Read
position, manager, Scratch and FGPR state held; only the render counter `PU+0x90` and the envelope advance; the next
block resumes from the held state. Worker 4 runs, critic 3 held-out (modes 0, 1, 2); "untouched", "previous block",
"advanced state" and a planted 0.25 prefill fail.

**A-F034 (confirmed, static): no cross-thread hand-off inside one track's player work.** 5 `pthread_create` sites;
render is reached via `TrackUnit::processBlock`; `MultiTrackUnit` `0x1c4ff8` runs each track inline or as one pool job
(ALSA or `AudioWorkerSC3/SC4/RC3/RC4`); pool execute `0x1539c0` spin-waits for the done counter. So the rig's
single-thread order is the firmware's for one track. Limit: rests on a vtable-slot argument.

**A-F035 (confirmed, emulated + static): the Scratch engine is one persistent per-track object; the ratio-1 snap
tests the signed rate.** Persistent model (f, G, `+0x4c`, sections kept; I reset at trigger; FTZ; reverse) bit-exact on
random 2–6-voice sequences (−2400…+2400 cents, reverse): worker 821,072/821,072 (50), held-out 305,440/305,440 (20),
critic 315,280/315,280. **Revises A-F018:** `0xde900` reloads the signed rate, so reverse at ratio −1 is never
snapped. The flush constant (decoded from `0x12d88`/`0x12da4`) is unreachable.

**A-F036 (confirmed, static + emulated): a pitch change during a voice is dropped.** Setter `0x165210` parks it
(`+0x1e0` = 1); `0x1673e4` → `0x167560` → `0x164ca4` returns early on an unchanged mode without writing cents; `0x16756c`
clears the flag. Neither this voice nor the next gets it; with no voice, a same-mode call also ignores its cents.
Worker 23,904/23,904 (12 sequences), critic 3 more exact; step-at-next-block, glide and kept-until-next-voice fail.
Scope: direct setter path; per-voice pitch via `+0x170` → `0x1648d4` not covered.

**A-F037 (confirmed, emulated + static): stop and sample end leave the engine state carried.** Stop `0x16392c` writes
only `+0x1a4`/`+0x1ac`; with the rig's envelope the voice keeps sounding (9,840/9,840 over 6 sequences). Forward past
the end 1.60 keeps reading (zeros from the reader stand-in; real reader not established); reverse below 0 gets zero
gain (`0xe10d8`). The rate is pushed at each voice start (`0x166f1c`) and each block (`0x167454`). Next voice bit-exact:
13,120 + 6,712 (worker), 2,288 (critic). Not run: stop through a real release envelope.

**A-F038 (confirmed, emulated + static): field table.** Scratch object 0xa8 bytes, section objects 0x38. Trigger,
mid-voice setter, stop, sample end and 0→1→0 carry f, G, `+0x4c` and sections. Set-source (`0xdef00` → slot 2
`0xe02e4`) and the switch back from mode 2 (`0xdf2a0`–`0xdf2b8`) zero the sections; set-source also restarts the read
position. 0→2→0 static only (Scratch renders ~3 blocks after the switch; not modelled).

**A-F039 (confirmed, static): `PlaybackData+0x48` is the sample BPM, produced only by `0x15d630`.** Writers `0x15d7c4`
and `0x15ff74` store its return; ctor, reset and vt+0x18 store 0.0. At 0.0, `0x15d7c4` sets the BPM string to "Off".
Project tempo = `ClockManager+0xd0`. Open: which events reach the two (virtual) writers.

**A-F040 (confirmed, static + emulated): source order and the `.wav.dat` law.** (1) reader vt+0x34 if > 0 (`guess`:
never set). (2) `.wav.dat`: non-zero bpm field as is; else 60000 / ((1000/44100) × (frames / (bar × 4))) in double,
fixed rate 44,100, accepted 30.0 ≤ BPM ≤ 440.20000000000005, else 999.0 → 0.0. (3) sample count ≠ frames, no info
file, or not .wav/.aif(f): estimate `0xba8f0` (largest power-of-two beat count ≤ 180 BPM, ceil) and write-back of
bar. The A-F010 one-line form differs in the last bit. Worker 78 cases (40 held-out), critic 95 (edges ±1 ulp,
NaN/inf/denormal, 18 estimates) bit-exact; 3 beats/bar, frames−1, float32, bpm ignored, no 999→0 fail. Stand-in: the
info-file parse was skipped (field mapping static-only).

**A-F041 (confirmed, emulated): end-to-end speed = clamp(f32(ClockManager+0xd0 / sample BPM)).** With `+0x48` written
by the real `0x15d7c4` in the rig: bit-exact on 22 worker + 16 critic pairs (modes 1 and 2, every clamp edge, 0 → 1.0;
the A-F010 case gives 0.7455329). A NaN bpm field gives a NaN speed.

**A-F042 (confirmed, loop deliverable): the loop's speed-law model and check.** Not published here, because its check
compares against a stored record of emulator output rather than recomputing it at run time. Its own limits: ceil →
floor/round in the estimate and a reordered write-back are not caught by its cases.

**Model fix in this repository.** `tools/player/scratch_persistent.py` tested the snap on |ratio|, which A-F035 shows
is wrong for a reverse voice at ratio −1 with a carried fraction. It now uses the signed ratio, and
`tools/player/verify/check_resmpl.py` gained direction-switching voice pairs into speed 1.0: 30,192 of 30,192 engine
samples bit-exact; the |ratio| version gets 25,248.

## 2026-12-16, loop cycle A-H007 (worker/critic, emulation only)

OFF mode (Scratch engine), forward. Rig: the published PlayerUnit rig in `tools/seq/verify` with the real PPM, voice
parameter, loop setup and Scratch code; reader and envelope stand-ins.

**A-F043 (confirmed, static): region fields.** `PlaybackData` `+0x24` start, `+0x28` loop start, `+0x2c` length,
`+0x30` loop flag, in frames. `0x15edec`: start′ = max(start, 0) → `PU+0x158`; end = min(raw start + length, sample
length) → `PU+0x15c`; loop start → `PU+0x164`; loop flag → `PU+0x160`/`+0x95`. Read only by voice start `0x166948`.
Parameter locks and LFO offsets static-only; loop-sync offset `PU+0x180` not modelled.

**A-F044 (confirmed, static + emulated): loop.** `0x166b04` (voice start and every block) passes lo = max(loop start,
0), hi = end; a loop shorter than 128 frames is disabled in the engine while `PU+0x95` stays 1. Wrap in `0xde7bc`:
I ≥ hi → I = lo, fraction carried, no crossfade (the declick setter has no caller). Worker 80/80 build cases
(495,616 samples), held-out 14/14 + 12/12, real reader path 10/10; critic 8 new cases 27,392/27,392. Wrap to start,
fraction reset, inclusive end, 8-frame fade and end ± 1 all fail.

**A-F045 (confirmed, static + emulated): split block at a wrap.** A wrap inside a block (not the voice-start block)
splits the render into two engine calls; `0xe0d10` indexes the fraction by frame alone, so the second call uses the
block's first fractions. No effect at pitch 0; a model without it fails 25/80.

**A-F046 (confirmed, static + emulated): loop-off end.** `0x1664a0` zeroes only after the last frame exactly on the
end; with no exact hit frames past the end play. `0x1677c4` clears `PU+0x94`; the Amplifier is not touched. A loop
disabled for being short never stops. The real read path returns zeros past the sample length. Retrigger 5/5
bit-exact. Caveats: the rig clears output blocks; envelope stand-in.

**A-F047 (confirmed, loop deliverable): the loop's region model and check** (recomputes from the user's own app; 74
cases, 492,160/492,160; planted errors fail). Not published here yet: it builds on the loop's newer Scratch model,
which differs from `tools/player/scratch_engine.py`.

## 2026-12-16, physical unit, round 7 (LFO destinations, PHASE OFFSET; all settings restored)

The same unit, app process and recording setup as round 6: both outputs at line level, and the same steady test
signal. That signal is track 9 with LENGTH 2,138, LOOP ON and HOLD INF, a 1,216-frame loop. Levels are RMS over
one loop period. The loop period is read from autocorrelation in 4,096-sample windows every 50 ms. Capture list:
[unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-7-lfo-destinations-velocity-note-off).
Nothing was saved. Every changed value was set back and checked on screen, including LFO NONE / SINE / 21 / 63 / 0
/ Trigger / Full / SYNC off and LENGTH 33,486. The settings-file MD5 and `reserve4` were unchanged before and after.
Scope `physical-unit`, one take per point unless stated; not reviewed by the loop's critic.

**A-F140 (unit): LFO → AMP ENVELOPE VELOCITY changes nothing, even on a voice whose level follows the VELOCITY
setting.** `likely` (physical-unit; one take, DEPTH +32). This settles A-F126.
- *Superseded (round 8, A-F150): the LFO was 0 at every note-on in this setup; VELOCITY does respond.*
- **The voice does follow the setting:** VELOCITY 127 → −10.66 dBFS, 64 → −17.56 dBFS (S-F071).
- **With VELOCITY 64 and the LFO on VELOCITY** (SINE, SPEED 64, so T 4.1 s; DEPTH +32; Trigger):
  - A 9 s note stayed at −17.56/−17.57 dBFS in every one of 36 windows, 0.25 s apart.
  - A train of 20 short notes, 0.45 s apart, gave −17.56/−17.57 for every note.
- If DEPTH +32 moved VELOCITY by 32 at note-on or during the note, the level would have changed by several dB.
- The DEPTH −32 part of the take was lost to a recorder overrun.

**A-F141 (unit): LFO → PLAYBACK LENGTH moves the region end by about 19 frames per DEPTH step on this track; the
loop period follows the LFO.** `likely` (physical-unit)
- **Trough of the loop period** (base 1,216), from the shortening half-cycle:

  | DEPTH | Trough | Change | Per step |
  |---|---|---|---|
  | −8 | 1,071 | −145 | 18.1 |
  | ±16 | 913 | −303 | 18.9 |
  | −32 | 609 | −607 | 19.0 |

- The swing is linear in DEPTH. 64 steps would be about 1,214 frames, close to this track's 1,216-frame loop
  body. Whether the scale is the loop body, LENGTH or a fixed number was not separated (one track).
- **Sign:** negative DEPTH shortens first and positive DEPTH lengthens first, as on volume (A-F109).
- **Lengthening half:** it could not be measured, because the autocorrelation locked onto a 674-sample
  periodicity in the waveform.
- **At DEPTH −32:** the take showed short dropouts in the lengthening half (sound below −60 dBFS for 0.04–0.2 s).
  The cause was not studied.

**A-F142 (unit): LFO → PLAYBACK LOOP START shortens the loop in both half-cycles, by up to 303 frames at
|DEPTH| 16, and DEPTH +16 and −16 gave the same trace.** `likely` (physical-unit; one take per sign)
- The loop period swung 1,216 → 913 → 1,205 → 913 … with two troughs per 4.1 s cycle.
- So the movement is rectified, or the loop start is limited so that it can only move later (`guess`). The trough
  size equals LENGTH's at the same |DEPTH| (A-F141).

**A-F143 (unit): LFO → PLAYBACK START moves only the note's start point, which is sampled at note-on.** `likely`
(physical-unit; trains of 16 notes, 0.3 s apart, at DEPTH 0 and ±16)
- **Trigger mode:** every note started at offset 0 ± 1 frame. The LFO restarts at 0 with each note (A-F123), so
  START sees 0 (SINE, PHASE OFFSET 0).
- **Free mode:** start offsets varied from note to note, by hundreds to over 2,000 frames, and some notes were
  silent.
- The scale was not resolved: the content after START repeats with the 1,216-frame loop, so offsets are
  ambiguous.

**A-F144 (unit): LFO → AMP ENVELOPE HOLD changed no note length.** `likely` (physical-unit; one train)
- *Corrected (round 8, A-F146): this take ran with DESTINATION ATTACK, not HOLD. HOLD is measured in A-F148.*
- **Setup:** HOLD 32, LOOP ON, RELEASE 24, LFO in Free mode, DEPTH +16; 16 notes 1.3 s apart, each left to end by
  itself.
- Every note lasted 0.54 s to −60 dBFS (the 0.48 s values are one note split by the threshold in the release),
  the same as the three DEPTH-0 notes before them.

**A-F145 (unit): PHASE OFFSET has 100 values, 0–99, and CC 62 = v sets ⌊99v/127⌋ (S-F069).** `confirmed` (screen)
- What PHASE OFFSET does to the waveform was not recorded.
- **Not measured this round:** Trigger On, SEND AMOUNT, ATTACK, RELEASE, the FX and MIDI CC destinations, and
  Free mode's start point.

## 2026-12-16, physical unit, round 8 (LFO envelope, send, FX and MIDI destinations; PHASE OFFSET; Trigger On; all settings restored)

Same unit, same rules: RAM only, nothing saved, every setting restored and read back on the screen, the settings-file
md5 and the erased reserve4 partition checked before and after. Test voice as in rounds 6–7: the steady loop on track 9
(LENGTH 2,138, LOOP ON, both outputs). To give the LFO a known value at note-on, most takes use SQUARE in Trigger mode
at SPEED 127 (16 s period), so the LFO sits at +1 × DEPTH for the first 8 s of each note. The code account of the
LFO (A-F153) was traced in the same round. Captures: [unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-8-lfo-envelope-send-fx-and-midi-destinations-phase-offset-trigger-on).

**A-F146 (unit): correction to A-F144. Round 7's "HOLD" take ran with DESTINATION ATTACK, not HOLD.** `confirmed`
(screen grab of that take)
- The round 7 screen grab taken after the destination was chosen shows DESTINATION ATTACK. The list cursor had
  landed one row early; the take's own note says HOLD.
- So A-F144 measured ATTACK with ATTACK 0, HOLD 32, Free mode, SPEED 64 (4.11 s period), DEPTH +16. Re-reading that
  capture, about half of the 16 DEPTH +16 notes have a longer attack, growing toward the LFO's peak. The count depends
  on the method:
  - a 10–90 % rise on a 2 ms envelope singles out four notes (13.3, 17.2, 21.1 and 25.0 s, three notes apart) at
    104–186 ms, against 20–22 ms for the rest;
  - twice the time to half level (the A-F147 method) finds eight: 5.37, 7.97, 9.27 and 11.87 s at about 6–46 ms, and
    the same four at 90–142 ms.

  Eight of 16 is what a free-running sine, positive half the time, predicts. This is ATTACK set per note from the
  running LFO and clamped at 0 (`likely`).
- A-F144's statement about HOLD is withdrawn; HOLD is measured in A-F148.

**A-F147 (unit): LFO → AMP ENVELOPE ATTACK adds about 2 ATTACK steps per DEPTH step.** `likely` (physical-unit, one
take, att1, 10 notes; agrees with the static account A-F153)
- The attack time is taken as twice the time to half level (the attack is linear in amplitude, A-F104).

  | ATTACK | DEPTH | attack time | same as |
  |---|---|---|---|
  | 32 | 0 | 0.298 s | — |
  | 48 | 0 | 0.686 s | — |
  | 64 | 0 | 1.110 s | — |
  | 32 | +8 | 0.704 s | ATTACK 48 |
  | 32 | +16 | 1.110 s | ATTACK 64 |
  | 32 | +32 | 2.27 s | ATTACK ≈ 97 (code-derived; not measured as a reference) |
  | 32 | −8 | 0.10 s | ATTACK ≈ 16 (code-derived; not measured as a reference) |
  | 32 | −16 | 0 (no ramp) | ATTACK 0 |
  | 0 | +16 | 0.298 s | ATTACK 32 |

- This fits the code (A-F153): ATTACK = clamp(ATTACK/127 + A) with A = round(100·d/63)/100, i.e. +127·A steps.

**A-F148 (unit): LFO → AMP ENVELOPE HOLD works, with the same scale.** `likely` (physical-unit, one take, hold1, 9 notes; agrees with A-F153)
- Setup: OneShot, LOOP ON, ATTACK 0, RELEASE 0. Note length to −60 dBFS:

  | HOLD | DEPTH | note length | same as |
  |---|---|---|---|
  | 32 | 0 | 0.443 / 0.446 s | — |
  | 64 | 0 | 1.243 s | — |
  | 32 | +16 | 1.244 s | HOLD 64 |
  | 32 | +8 | 0.835 s | between |
  | 32 | −8 | 0.239 s | — |
  | 32 | −16 | silent | HOLD 0 |
  | 0 | +16 | 0.447 s | HOLD 32 |
  | 32 | +32 | 2.526 s | — |

- HOLD 32 at DEPTH −16 (an effective HOLD of 0 by the code), with ATTACK 0 and RELEASE 0, gave no sound at all
  (`likely`, one note; no HOLD 0 note at DEPTH 0 was played).

**A-F149 (unit): LFO → AMP ENVELOPE RELEASE works, and the offset is taken at note-on.** `likely` (physical-unit, one take, rel1; agrees with A-F153)
- Setup: GATE, ATTACK 0, HOLD 0, 1.0 s notes. Release time to −60 dBFS after the note-off: RELEASE 32 → 0.297 s;
  64 → 1.118 s; 32 at DEPTH +16 → 1.116 s; 32 at −16 → 0.144 s (the RELEASE 0 floor of this measure); 32 at +8 → 0.720 s.
- **Note-on, not note-off:** a note started at DEPTH 0, with DEPTH changed to +16 halfway through it, released in
  0.298 s (RELEASE 32). One started at +16 and changed to 0 released in 1.119 s. So the RELEASE offset is fixed when
  the note starts, as the code says (A-F153).

**A-F150 (unit): LFO → AMP ENVELOPE VELOCITY does work. A-F140 saw nothing because the LFO was 0 at every
note-on.** `likely` (physical-unit, one take, vel1, 11 notes; agrees with A-F153)
- At VELOCITY 64 (−17.56 dBFS): DEPTH +8 → −15.22, +16 → −13.48, +32 → −10.66 (= VELOCITY 127), −8 → −20.54,
  −16 → −25.52 (VELOCITY 32 is −25.95), −32 → −60.6 (= VELOCITY 1, S-F071). At VELOCITY 32, DEPTH +16 → −17.73 (just under
  VELOCITY 64).
- The code adds trunc(127·A) to VELOCITY and clamps to 0–127 (A-F153): +32 → 128 → 127, −32 → 1, −16 → 33.
- A-F140 used SINE in Trigger mode with PHASE OFFSET 0, so the value at each note-on was 0, and VELOCITY is not
  re-read during a note. That explains both of its results.

**A-F151 (unit): LFO → MIXER SEND AMOUNT moves the send by ±round(127·A) steps, continuously.** `likely`
(physical-unit, two takes, send1 and send2; agrees with A-F153)
- Send FX set to a flat 2 BAND EQ, so the return is a copy of the track; with send FX NONE, SEND AMOUNT changes
  nothing (send0). Calibration (send1, VELOCITY 32): SEND 0 → −25.95 dBFS, 32 → −25.51, 64 → −24.33, 96 → −22.66,
  127 → −19.93.
- With SEND 64: DEPTH +16 → −22.66 (= SEND 96), −16 → −25.51 (= 32), +32 → −19.93 (= 127, clamped), +8 → −23.48,
  −8 → −24.96.
- A note started at DEPTH 0 and changed to +16 mid-note ended at −22.65, so the send follows the LFO during the note.

**A-F152 (unit): PHASE OFFSET sets the start phase to OFFSET/100 of a cycle, and changing it jumps a running LFO
there.** `confirmed` for the start phases (one take, four offsets each within 0.1 % of a cycle, plus the screen
graph); `likely` for the Free-mode jump (one note, phfree)
- Trigger, SINE, MIXER PAN, SPEED 40 (T 1.643 s), DEPTH +32. The phase at each note's sound, fitted per note from
  the pan trace: OFFSET 0 → 0°, 25 → 90°, 50 → 180°, 75 → 270° (to within 0.1 % of a cycle). Here 0° means zero
  rising.
- The fitted pan swing is ±32.5–32.6 steps. That is 64 × 0.51 (A-F153), which accounts for round 6's "positive
  DEPTH one step wider".
- The page's waveform graph moves the same way (OFFSET 25 starts at the peak).
- **Free mode:** during one held note, PHASE OFFSET changed to 25, 50 and then 0. A sine of the known period fitted
  to each segment between changes started at 90°, 183° and 1° (an independent refit gave 91°, 181°, 1°): an absolute
  jump, not a shift.

**A-F153 (static): the `LfoProcessor` code account; settles A-H012's speed law and explains the envelope, mixer, FX
and MIDI destinations (the LENGTH, LOOP START and START scales were not traced).**
`static`; measured agreement noted per point.
- **Speed (free):** period = 62.5 + 15,937.5 · (SPEED/127)² ms (`0x34ccc8`). This matches every point of the
  A-F108 table to within 0.1 % (0 → 62.5 ms, 32 → 1.074 s, 64 → 4.110 s against 4.108 measured, 127 → 16.0 s). With SYNC, a 12-entry list of 16th-note
  lengths (A-F124).
- **DEPTH:** amplitude A = round(100·d/63)/100 for d ≥ 0 and round(100·d/64)/100 for d < 0 (`0x34d308`). So +63 and
  −64 give ±1.00, +32 gives 0.51 and +16 gives 0.25.
- **Update:** one value per 64-frame block (block function `0x1358bc`, run before the voice).
  - SINE and TRIANGLE use the block's mean value.
  - Other shapes, and any block that holds a retrigger, use the sample at the trigger position.
- **VELOCITY, ATTACK, HOLD, RELEASE:** read once, at note start (`0x167924` → `0x1641a4` → envelope trigger
  `0xc97dc`).
  - VELOCITY + trunc(127·A), clamped to 0–127.
  - The times: clamp01(setting/127 + A), then looked up in the envelope's time tables.
  - Measured: A-F147–A-F150.
- **VOLUME / PAN / SEND AMOUNT:** every block. Offset = value·N, rounded half away from zero, with N = 127 for VOLUME
  and SEND and N = 64 for PAN (`0x1c7a90`). Measured: A-F116, A-F117, A-F151.
- **FX1 / FX2 parameters (ids 100–155 / 200–255):** every block, clamp01(stored value + value) on the parameter's
  normalised range (Insert manager slots 13 and 10). Measured on the compressor's gain: F230.
- **MIDI CC1 / CC2 (MIDI tracks):** see S-F072.
- **Retrigger:** at the trigger offset + 44 samples (`0x13163c`), at phase OFFSET/100 of a cycle.
  - Trigger On Full takes FULL steps (type 15) only; Full & Half also takes HALF steps (type 11). Muted steps never
    retrigger. Free mode ignores Trigger On.
  - Changing PHASE OFFSET calls setPhase at once, in any mode (`0x134e14` → `0x101440`). Measured: A-F152, S-F073.
- **HOLD:** the code predicts the effect measured in A-F148. Round 7's "no effect" was the mislabelled take (A-F146).

## 2026-12-16, physical unit, round 9 (LFO LENGTH and START scales, Free mode start, Sample & Hold; all settings restored)

Same unit, process and rules as round 8 (RAM only, settings md5 and reserve4 checked before and after each run).
Static notes come from a second `LfoProcessor` / `PlayerUnit` trace on the 1.60 app binary. S = START, E = START +
LENGTH (the region end), LS = LOOP START, T = the sample's length, all in sample frames; A as in A-F153.
Captures are listed in
[unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-9-lfo-length-and-start-scales-free-mode-sample--hold-compressor-gain-pitch-bend).

**A-F154 (unit + static): LFO → PLAYBACK LENGTH with LOOP ON scales the negative half-cycle by the loop body
(E − LS).** `likely` (physical-unit, three loop bodies, one take each; agrees with the code)
- **Static.** The LENGTH setter (`0x1656a8`) stores the raw LFO value v. At note start (`0x166948`), negative v
  moves E by v·(E − S), and positive v by v·(T − E); if E is already at T, positive v shortens instead. E is clamped to
  [LS + 128, T] with LOOP ON, or [S + 128, T] with it OFF. With LOOP ON the loop end is also recomputed every block
  (`0x167350` → `0x166b04`), scaled by E − LS for negative v. That per-block term builds on the note-start E′; in
  these takes v was 0 at note-on (SINE, PHASE OFFSET 0, Trigger), so E′ = E and only the per-block term shows.
- **Unit.** SINE, SPEED 64, LOOP ON, HOLD INF, loop period by autocorrelation. Troughs of the loop period:

  | Loop body (E − LS) | DEPTH −16 (A = 0.25) | DEPTH −32 (A = 0.50) | body × A |
  |---|---|---|---|
  | 1,216 (round 7, A-F141) | −303 | −607 | 304 / 608 |
  | 2,138 | −533 | −1,068 | 535 / 1,069 |
  | 3,060 | −764 | −1,528 | 765 / 1,530 |

- So the round 7 "19 frames per DEPTH step" is 1,216 / 64: the per-block loop-end term with scale E − LS, not
  E − S (which would predict about 531 per step on that track). The positive half-cycle lengthens the loop toward T
  (`static`).
  Its size was not read, because the autocorrelation locked onto the sample's content there.

**A-F155 (unit + static): LFO → PLAYBACK START shifts the whole window by A × (T − S) for positive values, read at
note start.** `likely` (physical-unit, three START settings, 10 notes fitted; agrees with the code)
- **Static.** `0x165574` stores v. At note start (and on retrigger) `0x166948` shifts start, end and loop points by
  the same int(v·(T − S)) for v > 0, or int(v·S) for v < 0. If START is 0, negative v also moves forward. The start
  is clamped to [0, T − 128]. Nothing accumulates, because the base values are copied again at each note.
- **Unit.** Test conditions:
  - LOOP OFF, LENGTH 33,486, START 30,426, 21,206 or 11,986.
  - The LFO was held at +A at note-on by SINE with PHASE OFFSET 25 at SPEED 127 (Trigger mode). One check used
    SQUARE in Free mode, with PHASE OFFSET re-sent before each note, and gave the same offsets.
  - Each note's start was located in a DEPTH-0 note by matching a 128-frame log envelope, then refined on the
    waveform.

  The sample is quiet below −50 dBFS up to frame P. A note that starts before P is therefore heard from P. The
  measured shift is max(0, S + A·(T − S) − P). A free fit over the ten non-zero shifts gives T ≈ 107,130 ± 25, matching
  the maximum the LENGTH field reached (107,136). With T fixed there, P = 30,551 and every residual is 4 frames or
  less; the five zero-shift notes are also predicted 0. Two parameters, ten points, three different slopes T − S.
  P as a quiet lead-in is supported on its own: the DEPTH-0 note at START 11,986 sounds about 0.42 s (18,597 frames)
  after its note-on relative to the shifted notes, against P − S = 18,565.

  | START | A → measured shift (predicted) |
  |---|---|
  | 30,426 | 0.03 → 2,177 (2,176); 0.06 → 4,478 (4,478); 0.13 → 9,848 (9,847); 0.25 → 19,053 (19,053) |
  | 21,206 | 0.03, 0.06, 0.10 → 0 (0); 0.13 → 1,825 (1,826); 0.16 → 4,403 (4,404); 0.19 → 6,979 (6,982); 0.25 → 12,136 (12,138); 0.32 → 18,149 (18,153) |
  | 11,986 | 0.06, 0.13 → 0 (0); 0.25 → 5,223 (5,223) |

- Note lengths move with the window: the end shifts too.
- Negative DEPTH moves the window toward the sample start by int(v·S) (`likely`). It cannot be read by matching, because it
  moves into the quiet lead-in, but the delay from note-on to the sound gives it: S′ = S + int(v·S) predicts the
  onset delay relative to the fully shifted notes within about 1 ms, for DEPTH −4 and −8 at START 30,426, −8 at
  21,206, and −8 and −16 at 11,986 (for example 0.2879 s predicted, 0.2881 s measured). DEPTH −8 reads as
  A = 0.12, which fits the divisor 64 for negative DEPTH.
- Notes at A ≥ 0.38 were too far along for the reference note, or silent.
- This settles A-F143's open scale.

**A-F156 (static): LOOP START and PITCH.** `static`
- **LOOP START** (`0x1658fc`): the loop start moves by int(|v|·(E − LS)). The code takes `fabsf`, so it only ever moves
  later, which is why the loop shortens in both half-cycles (A-F142). It is clamped to [S, E − 128] and recomputed
  every block.
- **PITCH** (`0x164b34`): cents = base + int(2400·v), clamped to ±2,400 cents (±1,200 in one play mode). In another
  play mode (PlayerUnit +0xb8 == 1) the LFO is ignored. It is recomputed every block. This fits A-F118's ±24
  semitones at DEPTH 64.

**A-F157 (unit + static): the LFO phase restarts when the transport starts, in every mode; Sample & Hold holds the
running LFO's value at each step.** `likely` (physical-unit: track 16's MIDI CC output, three Free takes and one
S&H take; the code agrees)
- **Unit, Free.** SINE, SPEED 21 (498.3 ms), DEPTH 63, CC #7 base 64. At the pattern's first step after PLAY, the
  CC #7 value jumped (82 → 68, 117 → 68, 106 → 65) to near phase 0, rising, then ran on. The later steps and STOP
  caused no jump.
- **Unit, Sample & Hold.** All 31 held values, one per step over 8.5 s, were within 2 of 64 + int(64·sin(2π·t /
  498.35 ms, a fitted period; the speed law gives 498.27 ms)), with t counted from the first step.
- **Static.** Two listeners on the LFO set its reset flag (+0x169): `0x1315cc` on state +0x144 going 0 → 1, and
  `0x13160c` on counter +0x148 going −1 → 0. On the next block `0x1358bc` → `0x134fc4` restarts the oscillator at PHASE
  OFFSET, in every mode. Which listener fires at PLAY and which at the first step was not separated (`likely`). In
  S&H the trigger sets the latch flag +0x120 (FULL steps, or HALF too with Full & Half), and the block holds the
  free-running oscillator's value (the block mean, for SINE and TRIANGLE).
- This answers "Free mode's start point" and "what Sample & Hold samples" (A-F115).

## 2026-12-16, physical unit, round 10 (LFO LENGTH positive half, phase reset at PLAY; all settings restored)

Same unit, process and rules as round 9. Symbols as in A-F154: S, E, LS, T (T = 107,136, A-F155), A as in A-F153,
v = A × the wave value. Captures are listed in
[unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-10-length-positive-half-compressor-long-notes-lo-fi-preamp-delay-time).

**A-F158 (unit + static): LFO → PLAYBACK LENGTH with LOOP ON, positive half-cycle: the loop end moves by
v × (T − E), every block.** `likely` (physical-unit, one take, three DEPTH values; agrees with the code, A-F154)
- **Unit.** START 30,426, LOOP START 31,348, LENGTH 2,138 (E = 32,564, loop body 1,216, T − E = 74,572), LOOP ON,
  HOLD INF, SINE from 0 in Trigger mode (v = 0 at note-on), SPEED 64. Loop period by autocorrelation (400–8,000
  frames):

  | DEPTH | A | Peak (predicted 1,216 + A·74,572) | Trough (predicted 1,216 − A·1,216) |
  |---|---|---|---|
  | +1 | 0.02 | 2,705 (2,707) | 1,192 (1,192) |
  | +2 | 0.03 | 3,449 (3,453) | 1,180 (1,180) |
  | +4 | 0.06 | 5,687 (5,690) | 1,144 (1,143) |

- So the positive half uses the distance to the sample's end (T − E), and the negative half the loop body
  (A-F154), both every block. With v = 0 at note-on this shows only the per-block term. A take with v ≠ 0 at note-on
  (where the code also moves E at note start) was not made.

**A-F159 (static): what resets the LFO phase: transport start, or the end of a COUNT IN.** `static` (inferences
marked `likely`)
- **The listener interface.** The LFO's base at +0xc is an `ISequencerTransport::Listener` (vtable 0x845364).
  - Slot +8 is `0x13160c` (step changed): it sets the reset flag +0x169 when the step goes from negative to 0.
  - Slot +0xc is `0x1315cc` (state changed): it sets the flag on stopped (0) → playing (1) when its flag argument is 0.
  - Slot +0x10 does nothing.
  - On the next block `0x1358bc` → `0x134fc4` restarts the oscillator at PHASE OFFSET (A-F157).
  - Registration (`0x1968d8`) adds the LFO to the Sequencer's listener list and to the PlayHeadManager's.
- **PLAY** (`0x19818c`):
  - stopped → playing calls the state listeners with (0, 1, 0), which resets the LFO;
  - playing → state 2 (`likely` paused) does not reset it;
  - state 2 → playing does not either, because the stored state is 2: a resume keeps the phase (`likely`).
- **STOP** (`0x198558`) sets state 0 and position 0 without a reset, which re-arms the next PLAY.
- **COUNT IN** on: PLAY passes flag 1, so there is no reset at the press. The position starts at −4 × bars beats. The
  PlayHeadManager (`0x1a75f8` → `0x1a7498`) reports each 16th-step crossing, and the step −1 → 0 at bar 1 resets
  the LFO. Without a count-in the start is already step 0, so this path never fires.
- **Unit (A-F157).** The jump at "the first step after PLAY" is the transport-start path: start and the first step
  fall in the same audio block. The 0.9 s from the press is UI and injector latency (`likely`). Not tried on the unit:
  COUNT IN, pause/resume.
- **Incoming MIDI Start / Continue:** not traced. MIDI clock alone only moves the play-head position, so it should
  not reset the LFO (`likely`).

## 2026-12-16, loop cycles A-H008–A-H011 (worker/critic, emulation only)

OFF mode (Scratch engine). Rig: the published PlayerUnit rig in `tools/seq/verify`; reader, envelope settings and
LFO stand-ins as noted. Models and checks in `tools/player/` recompute from the user's own 1.60 file.

**A-F048 (confirmed, static + emulated): reverse flag and first frame.** `PlaybackData +0x31` → `0x15edec` →
`0x165a2c` (pending `PU+0x16c`, live `+0x96`); voice start copies it. A reverse voice starts at I = end; at pitch 0
the first frame is x(end) (forward x(start + 1)). The loop-sync offset is dropped in reverse. First frame end − 1
and a mirrored forward read fail.

**A-F049 (confirmed, static + emulated): reverse loop.** `PU+0x168` = max(min(raw start + end − loop start, sample
length), 128) without a loop-start lock (with a lock, static only). Reverse loop setup: lo = max(start, 0),
hi = max(+0x168, 0), disabled when hi − lo < 128. Wrap: I −= 1; I < lo → I = hi − 1; fraction carried, no
crossfade, A-F045 quirk applies. Worker 85/85 build (505,088 samples), held-out 14/14 (after one model revision),
critic 61/64 fresh + 11 targeted; the 3 misses are A-F051's unmodelled case.

**A-F050 (confirmed, static + emulated): reverse end and re-entry.** Loop off: zero fill after the last frame exactly
on start (only when the new position < start); the voice stops when new position ≤ start. Below frame 0 the next
block's position is position + end (when −position < end, else 0).

**A-F051 (confirmed, emulated + static): reverse lifecycle.** Retrigger after the end, mixing directions: state
carried (A-F037/A-F038). A mid-voice toggle with the loop on disables the loop for that block; the position carries
(toggle injected by a direct setter call). Not modelled: retrigger while the earlier voice still sounds.

**A-F052 (confirmed, loop deliverable): region model v2.** `region_loop.py` / `check_region_loop.py`: 151 cases (74
forward + 77 reverse), 958,848/958,848; `--plant`, `--plant-rev` and each `--alt` fail. Blind spots: voice off on
< start, no toggle loop-disable.

**A-F053 (confirmed, static + emulated): envelope stage order.** Voice render, then the Amplifier stage `0x167924` on
the same buffer: pending trigger → attack/hold/release from their indices, volume input `0x16435c`, trigger
`0xc97dc`; stage dispatch `0xc9068` (attack `0xc862c`, hold `0xc87b0`, release `0xc8894`, close). Volume latched at
the trigger, last multiply. volume(100) = 0.7645405530929565, the A-F005/A-F008 factor.

**A-F054 (confirmed, static + emulated): curves.** Setting tested `== 0` only (2, −1, −5 behave as 1). Attack: d += 1/N
(f64), linear f32(d), curve f32(1 − e³), e = 1 − d. Release: d −= 1/R, linear f32(d), curve f32(d³), output
((x·g)·c0)·vol. A float32 cube, dB-linear, square law and a float32 accumulator fail. Curve change mid-stage forces
linear (static only).

**A-F055 (confirmed, static + emulated): hold.** H = rint(f32(T_rel[i]·5512.5)) + 1; the counter is fed by attack and
hold frames, so attack + hold last max(N − 1, H − 1) frames. Hold 127 endless; release 127 non-decaying. Norm →
index round-half-even. 51/51 bit-exact (12 held-out), critic 12/12 fresh.

**A-F056 (confirmed, static + emulated readback): tables and volume law.** Time table `0x8a8a08`, attack `+0x240`,
hold/release `+0x440`, 128 floats each in 1/8 s, piecewise linear (all 256 entries match the closed form). Steps =
rint(f32(T·5512.5)); N = steps + 1, R = max(steps, 44). Volume `0x3492f8`: 0 → 0.0, linear segments 1–8, 9–14,
15–19, 20–126, ≥ 127 → 1.0. `tools/player/envelope_tables.py` prints the per-index values from the user's file.

**A-F057 (confirmed, loop deliverable): envelope model.** `envelope.py` / `check_envelope.py`: 51 cases (3,490,560
frames), 5 alternatives fail, plants fail. Weakness: a floor norm → index plant passes (all test norms are
multiples of 1/127).

**A-F058 (confirmed, static + emulated): velocity = volume index.** `setVelocity_PUnit` `0x1641d0` and the volume
setter `0x1642a4` write the same `PU+0x19c`; no other velocity gain. `bVelocityEffective` reaches a field nothing
reads (0/1/255 bit-identical).

**A-F059 (confirmed, static + emulated, round 2 after the critic): lock 4.** Replaces the track volume index for one
trigger, unclamped, only for trigger types with bit 2, or bit 0 with retrigger mode on; every apply clears the
lock flag.

**A-F060 (confirmed, static + emulated): volume input.** clamp(PU+0x19c + LFO term, 0, 127), LFO term
trunc(f32(x·127)) limited to ±127; latched at the Amplifier trigger. The scene path rewrites the input without
re-latching (static only, A-H017).

**A-F061 (confirmed, loop deliverable): volume model.** `volume.py` / `check_volume.py`: 52 static assertions, 78
cases (6 held-out, hashed before the model existed), 4 alternatives fail, plants fail.

**A-F062 (confirmed, static): no glide reaches a sample track's PlayerUnit.** CC 5 / CC 65 names only in the MIDI-CC
name list for the MIDI-track CC picker; MIDI-in dispatch has no CC 5 entry, CC 65 goes to an effect parameter; the
Glide widget sits with the filter effect's boxes (`likely`); every writer of the pitch fields sets the value at
once. Sequencer-side producers of pitch locks not traced; M.TMP static only.

**A-F063 (confirmed, static + emulated): the ratio smoother `0xde63c` is never engaged in OFF mode.** The rate push
always passes flag 1, which writes target and current rate. 18 trigger sequences (8 held-out) bit-exact to the
no-glide model with 0 smoother calls; forcing flag 0 gives smoother calls and differing output (control).

**A-F064 (confirmed, loop deliverable): glide check (negative).** `glide.py` / `check_glide.py`: pitch law
5,201/5,201 values, 18 scenarios bit-exact, positive control 2,472/2,472 with linear-in-cents and one-pole
alternatives failing; plants fail.

**Not loop-reviewed: unit volume step.** The emulated volume law gives −9.46 dB for index 50 → 25; the unit measured
−12.0 dB for VOLUME 50 → 25 (A-F106). Open (computed with `tools/player/envelope.py`, 2026-12-16).

## 2026-12-16, loop cycles A-H012 (two parts) and A-H013 (worker/critic, emulation only)

Run one cycle at a time after the host ran out of memory during the first A-H012 critic (11 emulator checks in
parallel); the loop now runs at most 2 at once.

**A-F065 (confirmed, static): LFO block order.** The track's LFO processBlock runs before the PlayerUnit render in the
same TrackUnit block, so its value reaches that block. It renders into its own buffer (N = 64 in the rig).

**A-F066 (confirmed, static): LfoProcessor object and receiver.** Fields: speed, depth, phase offset %, destination,
type 0…6 = oscillator waveform, mode Trigger 0 / Free 1 / Sample & Hold 2, Trigger On Full 0 / Full and Half 1,
sync, bypass, lock blocks. Trigger receiver: Trigger mode, FULL (type 15), or also HALF (11) with Full and Half →
retrigger at event offset + 44; Sample & Hold: same types request a new value, no +44; Free: nothing.

**A-F067 (confirmed, static + emulated): player destinations.** PPM listener `0x156ca4` sets one PlayerUnit term and
zeroes the others: pitch `PU+0xd0` = trunc(f32(x·2400)) cents; start, loop start, length; volume `PU+0xd4`
(A-F060); attack, hold, release. Pitch in OFF mode: `0x164b9c` adds the term to the track pitch, clamps ±2400 and
sets the ratio every block (not via the stretch setter, so A-F036's drop does not apply). 12,456/12,456 Scratch
samples per type bit-exact.

**A-F068 (confirmed, static + emulated): LFO laws.** SYNC off: period = 62.5 + 15,937.5·(i/127)² ms (float32). SYNC
on: (15,000/BPM)·num/den ms with the 12 fractions 1/2 … 128 sixteenths. Depth: round(d/63, 2) for d ≥ 0,
round(d/64, 2) below. Phase offset o/100. Block value: mean for types 0/1, the sample at the event offset for 2–6
and at any retrigger; clamped ±1. Retrigger: render to offset + 44, re-init, render the rest.

**A-F069 (confirmed, loop deliverable): LFO model part 1.** 396 cases (79,200 blocks) and the critic's 70 held-out
cases (16,100 blocks), 0 mismatches.

**A-F070 (confirmed, static + emulated): LFO lifecycle.** Transport start and count-in re-init at sample 0 of the
next block; scene switch / scene edit re-read the settings there; edit-begin blocks direct setters; message-thread
setters post a task. 20 sequences + the critic's 30 held-out, 0 mismatches.

**A-F071 (confirmed, static + emulated): setWaveform during a run.** Converts the old waveform's position to the new
one; switching to RANDOM draws a new random offset at once. All 42 type pairs × 2 speeds × sync off/on, 0
mismatches. The triangle-wrap and saw-direction branches cannot change LFO output, so no test covers them.

**A-F072 (confirmed, static + emulated): other destinations.** Mixer volume fader / pan / volume knob:
round-half-away(x·k) with k = 127 (volume) or 64 (pan), applied after the LFO and before the PlayerUnit. Effects
(dest 100–155, 200–255): clamp(base + x, 0, 1). MIDI: every 8th block, 13 destinations. Which MIDI message each sends:
not confirmed.

**A-F073 (confirmed, static + emulated): processMono** is the LFO's only render; 336/336 outputs match.

**A-F074 (confirmed, loop deliverable): LFO model part 2.** `lfo.py` / `check_lfo.py` with lifecycle, shape change,
mixer/effect/MIDI laws and processMono; alternatives and plants fail.

**A-F075 (confirmed, static): choke group.** Stored per track, default −1, setter clamps to −1…7 (screen 0…8). The
Sequencer's per-block resolver `0x1c3d38` takes the tracks with a FULL step this block (muted and −1 skipped); in
each group the lowest track index wins, other same-block triggers of the group are choked, and every other track
of the group is stopped (muted ones too; no self-choke).

**A-F076 (confirmed, emulated + static): choke audio.** The 44-sample Amplifier close, from block frame 0; a pending
voice start is cancelled. 63 cases (24 held-out), 95,488 frames bit-exact; 3,000/3,000 random resolver configs.
Hard cut, own release, close 43/45 and close at the step offset fail. Limits: pitch 0, HALF steps not modelled, 79
frames differ only in the sign of zero, same-block order `likely`.

**A-F077 (confirmed, emulated): choke lifecycle.** Other groups unaffected; self-retrigger as with no group; group
change applies at the next resolver call; retrigger after a choke has normal FULL timing.

**A-F078 (confirmed, loop deliverable): choke model.** `choke.py` / `check_choke.py`; planted errors fail.

**Cross-check with the unit (not loop-reviewed).** The emulated laws agree with the round 4–6 unit readings in
`docs/sample-player/lfo.md`: free period 0.0625 s at SPEED 0 and 16.0 s at 127 (unit 15.993 s); 12-entry SYNC list;
pitch about 38 cents per DEPTH step (unit 3/8 semitone); pan DEPTH +32 one step wider (unit A-F117/A-F120).

## 2026-12-17, desk check: the +12 start fraction predicted from the +7 take (emulation, not loop-reviewed)

Addendum to A-F014 and A-F015, prompted by an adversarial review (item L7): A-F015's ⅓ was a one-parameter fit to
the +12 take alone. Here the fraction is **predicted** from the voice before it and then compared with the
recording. No new A-F number: this checks A-F015 and does not add a claim about the engine. Not reviewed by the
worker/critic loop.

- **Sequence on the unit.** The take script played pitch 0, +7, +12, −12 and 0 again, one injector pad hit each,
  in that order, on track 1 (TIME STRETCH OFF, loop off, 16,439-frame sample), at least 6 s apart (1.5 s wait, 4.5 s
  recording) with only PITCH encoder turns between hits. So each voice reached its end before the next hit, and the +12 voice followed the
  +7 voice directly.
- **Prediction (emulated).** [check_p12_carry.py](../../tools/player/verify/check_p12_carry.py) plays that sequence
  through the published rig (real PlayerUnit, PPM and Scratch engine; region start 0, length 16,439, loop off) and
  through `region_loop.Player`. The pitch-0 voice leaves the fraction at 0.0 whatever came before it (three
  different earlier histories give the same result: ratio-1 snap, A-F018). The +7 voice runs 173 engine calls,
  11,028 frames, and stops at the end of the block in which it reaches the end (A-F046). It leaves the fraction at
  **0.330793619**, and the +12 voice's first frame reads that value. Emulation and model agree bit-exact.
- **Against the recording.** The unit null-test script (the A-F015 scan, same calibration, one gain and one
  sub-sample offset fitted) at f₀ = 0.330793619: **−43.60 dB**. The earlier fit's grid gave −43.2 dB at 0.35, and a
  0.01 grid gives its best value, −43.56 dB, at 0.33. Start at 0 gives −30.46 dB.
- **What it depends on.** (1) The +7 hit was dispatched at offset 0 in its block, and the voice started 44 frames
  later (S-F050). Offset 0 for a realtime hit while stopped is F195 (instruction level, F-effects ledger); on the unit
  S-F062 shows pad hits at a fixed in-block phase but not which one. The offset was not measured on the unit. With
  `--sweep`, other offsets give other answers: even offsets 0.32–0.43 (only 0–22 and 58–62, 15 of 64, stay within
  0.30–0.37, where the residual is within 1.3 dB of the best), odd offsets 0.82–0.92, which null the take to only
  −26.5 to −27.7 dB, worse than a start at 0. (2) The pitch reached the engine unchanged by the path used to set it:
  on the unit the PITCH encoder, which the rig does not model (A-F036 covers only the direct setter); the rig sets it
  through mode 1 and back (A-F038), and the script checks that this leaves the fraction unchanged.
- **Reading.** Conditional on offset 0, A-F015's carried fraction is derived from the voice before the +12 take
  instead of fitted to it, and it nulls that take as well as the +7 take (−43.6 vs −42.5 dB). Strictly a
  retrodiction: ⅓ was known before the computation. `likely` (physical-unit recording, emulated derivation, one
  take). The linear-interpolation and no-pitch-down columns of A-F014 were not refitted with the carried fraction.
- Recordings and the null-test scripts stay unpublished (commercial sample).

### 2026-12-17: physical unit, round 11 (track VOLUME and VELOCITY laws; all settings restored)

Same unit (1.60), MIDI path and recording setup as rounds 6–10 (both outputs, line level). Recordings are kept on the
owner's machine and not published. Track 9 (S1) and track 1 (S4). Every setting was put back and read on screen. Takes
and method: [unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-11-volume-and-velocity-laws-transport-in-insert-effects).

**A-F170 (unit + static): track VOLUME (CC 7) follows the mixer table at `0x83e050` exactly; this settles A-F106.**
`confirmed` (physical-unit, both outputs; the table itself is `static`) — A-H010
- **Static.** The VOLUME index selects a gain from the 128-float table at `0x83e050`: 0 → silence; 1–9 → −54, −50, −48,
  −46, −45, −44, −43, −42, −41 dB; 10–100 → (i/100)²; 101–127 → 2^(ln(i/100)/ln 1.27), with 127 = +6.02 dB.
- **Unit, notes.** Each note was aligned to a reference note on its full waveform, then a least-squares gain was fitted.
  Relative to volume 50, two passes gave 127 +18.01/+18.01, 100 +12.04/+12.03, 75 +7.04/+7.05, 25 −12.04/−12.04 and
  10 −27.98/−27.97 dB. The table gives +18.06, +12.04, +7.04, −12.04 and −27.96. L and R agree within 0.03 dB.
- **Unit, held loop.** One looping note (LOOP ON, HOLD INF) with VOLUME stepped down every four passes; each 0.74 s pass
  was fitted against a volume-100 pass of the same audio. 10, 5, 3, 2, 1 read −39.98, −44.98, −48.00, −49.97, −54.01 dB
  (table −40, −45, −48, −50, −54), and 0 was silent (−100 dB or below). A change takes effect within one pass.
- **Correction of the comparison.** The −9.46 dB "emulator prediction" for 50 → 25 came from the voice Amplifier's
  volume law (`0x3492f8`, A-F171), which is the track's VELOCITY setting, not VOLUME. Round 3's −12.0 dB was right.
  Its single-note low-volume readings were noise-limited; round 11's first single-note try at volume 1 also misread
  (−50 instead of −54 dB) until the held-loop method was used.

**A-F171 (unit + static): the track's VELOCITY setting (CC 26) follows the Amplifier volume law `0x3492f8`.**
`confirmed` from 127 down to 10 (physical-unit, both outputs, two passes); below 10 not measured — A-H010
- Relative to VELOCITY 127, at VOLUME 100: 100 −2.33, 75 −5.25, 50 −9.66/−9.67, 25 −19.13/−19.14, 10 −35.82/−35.88 dB.
  `tools/seq/voice_trigger.py volume()` gives −2.33, −5.25, −9.67, −19.13, −35.83.
- VELOCITY 1 (−50 dB by the law) read −44 and −47 dB: too close to the noise floor to be measured by single notes.
- So the two settings are separate gain stages with different laws: VELOCITY is a dB-linear-segment law into the voice
  (100 → −2.33 dB), and VOLUME is the mixer fader, whose table is square-law (100 → 0 dB, 127 → +6 dB).

### 2026-12-17: physical unit, round 12 (VELOCITY timing, LFO pause and resume; all settings restored)

Same unit (1.60), MIDI path and recording setup as round 11. Captures are listed in
[unit-captures-2026-12-16.md](unit-captures-2026-12-16.md#round-12-saturation-point-distortion-dynamics-flanger-feedback-fast-phaser-lfo-pause).

**A-F172 — (unit) The track VELOCITY setting (CC 26) applies at note start; changing it under a held note does
nothing.** `likely` (physical-unit; one take)
- Track 1, one held looped note, FX1 Filter. CC 26 was stepped 127, 100, 80, 64, 50, 40, 30, 20, about 2.2 s per step.
  At every step the GAIN 85 pass rms was −22.5 dB and the GAIN 127 pass rms −13.6 to −13.7 dB (sat1, passes 0–51). Set before a note, CC 26 follows A-F171's law.
- This matches what round 8 found for the envelope destinations, which are read only at note start.

**A-F173 — (unit) Pause and resume keep the LFO phase; only PLAY from stopped resets it.** `likely` (physical-unit;
one take); COUNT IN not tried
- Track 16 (MIDI) LFO → CC1 PARAMETER 3 (CC #7, base 64), SINE, SPEED 21 (498.35 ms, A-F157), DEPTH 63, Free mode.
  The unit's MIDI OUT was recorded, and a sine of that period was fitted in 0.3 s windows to get the phase.
- PLAY from stopped: phase 0.594 → 0.488 cycles. The reset time this implies is 2.25 s after capture start, inside the
  press's 1.4–2.8 s window.
- PLAY while playing → paused (screen 001:01:03, play LED off), then PLAY again → playing: no jump (0.490 → 0.492,
  which is the drift of the fitted period).
- STOP: no jump. PLAY from stopped again: 0.494 → 0.593, which implies a reset at 15.65 s, inside the 14.8–16.2 s
  window.
- This agrees with A-F159: stopped → playing resets, and the paused state 2 → playing does not.
- Not tried: COUNT IN. Where that setting is stored is not known, and it might be written to the settings file.

## 2026-12-17, loop cycles A-H014, A-H018 and A-H017 (worker/critic, emulation only)

**A-F079 (confirmed, static + emulated): load path and formats.** Reader open → loader `0xc021c` → decoder factory
`0xbcae8` → analyze → rate test → page allocation → raw read. Detection by extension only (.wav; .aif/.aiff, any
case); two decoders. Accepted: WAV PCM (LE); AIFF and AIFC NONE / twos / in24 (BE); AIFC sowt (LE); 16 or 24 bit;
1 or 2 channels; 44,100 Hz. Everything else is refused with a status code (1 format, 2 no file, 3 pool full, 5 short
data, 6 byte rate 0, 9 too long), and the reader then has no source. The pages hold the raw file bytes; conversion
happens at read time. No resampler is reached. Correction: `0xbc290` is the big-endian AIFF 16-bit stereo converter
(WAV 16-bit stereo uses `0xbc370`; A-F046 unaffected). 28/28 gate cases equal.

**A-F080 (confirmed, emulated + static): conversion.** x = int_n × 2^−(n−1), exact in float32; eight converters
always write stereo pairs, mono copied to both channels, zeros outside the sample. 96 cases / 5,376 reads bit-exact;
1/(2^(n−1)−1), swapped endianness, swapped channels and mono → 0 fail.

**A-F081 (confirmed, static + emulated): sample rate.** Only 44,100 Hz is accepted; 48,000, 22,050 and 96,000 Hz are
refused at load (silence, as A-F032), not resampled. Scope: the player load path; an import step before it is not
examined.

**A-F082 (confirmed, static + emulated): memory limits.** One 256 MiB pool (65,536 pages of 4,096 bytes) for all
samples; at most 2,822,400 frames (64.0 s) per sample, refused above (not truncated), checked before the pool; a full
pool refuses the load. Emulated with 8–4,200-page pools.

**A-F083 (confirmed, loop deliverable): decoding model.** `sample_decode.py` / `check_decode.py`; constants read from
the user's file, test files built at run time; planted errors fail.

**A-F084 (confirmed, static + emulated): MIDI-in CC dispatch.** A 36-entry pointer-to-member table: the published
35-CC map plus CC 3. CC 7 → `0x145250`, CC 26 → `0x145014`. Correction: `0x14c3f8`, called the LFO's "MIDI consumer"
in the A-H012 notes, is a MIDI **output** routine (the track output formatter), not the CC consumer.

**A-F085 (confirmed, static + emulated): VOLUME and VELOCITY are separate paths.** CC 7 sets the TrackUnit volume
parameter; the VolumeFader multiplies by table `0x83e050`[v] (128 float32, index = CC value, 127 → 2.0). CC 26 sets the
scene's Amplifier volume index, used at the next trigger through the law `0x3492f8` (A-F056, A-F060). Neither changes
the other's field; the fader table is not referenced from player or Amplifier code. Both act on sample tracks only.

**A-F086 (confirmed, emulated, against unit numbers): laws.** Fader table bit-exact for 0–127; Amplifier law 128/128.
Every unit ratio the owner measured on 2026-12-16 (both outputs) is matched within ±0.05 dB: VOLUME vs 50 at 127,
100, 75, 25, 10 (+18.06 / +12.04 / +7.04 / −12.04 / −27.96 dB) and vs 100 at 5, 3, 2, 1 (−45 / −48 / −50 / −54 dB, 0
silent); VELOCITY vs 127 at 100, 75, 50, 25, 10 (−2.33 / −5.25 / −9.67 / −19.13 / −35.83 dB). With the tables swapped
14 of 15 fail.

**A-F087 (confirmed, emulated): where VOLUME applies.** At the end of the track's block, after the PlayerUnit, pan and
mute; a change ramps linearly over 100 samples (rounded float32 step); a retarget mid-ramp starts from the current
gain. VOLUME × VELOCITY is a plain product. Ramp start against CC arrival on the unit's threads: `likely`.

**A-F088 (confirmed, loop deliverable): VOLUME / VELOCITY model.** `volume_cc.py` / `check_volume_cc.py`; the owner's
unit ratios are text constants; planted errors fail.

**A-F106 resolved (2026-12-17; the unit round 11 entries A-F170 and A-F171 reach the same result).** The unit's −12.0 dB for VOLUME 50 → 25 is the fader law (−12.04 dB); the −9.46 dB
it was compared with is the VELOCITY law. Not a mismatch: the wrong table had been used. Credit: the owner's unit
measurement of VOLUME and VELOCITY on both outputs, 2026-12-16.

**A-F089 (confirmed, static): scene path on the PlayerUnit.** Scene listener `0x15a510` → `0x165ef8` sets the pending
flag, in-block offset and payload; the render starts the Amplifier close at the offset and counts down to the swap;
the swap installs the new scene's sample and settings; reset `0x1632c8` clears a pending scene.

**A-F090 (confirmed, emulated): no crossfade in the voice.** The sounding voice gets the normal 44-sample close
(A-F076) from the scene offset; at offset + 44 the track switches to the new scene with the voice off; nothing fades
in; a trigger pending in that block starts at the switch on the new sample. Old and new never overlap. Scope:
PlayerUnit output; a TrackUnit/mixer ramp is not ruled out (critic: inconclusive). Mode 0, loop off, pitch 0.

**A-F091 (confirmed, emulated): scene model bit-exact.** Impulse, sine and noise at several offsets including
block-straddling; 14 alternative laws fail; critic held-out 40/40.

**A-F092 (confirmed, emulated): scene lifecycle.** 26 sequences: a stale HALF latch fired by the scene path; a stop in
the same block cancels the swap and hard-cuts the voice at block end; some FULL/scene overlaps and the bypass flag give
a hard cut; the Amplifier gain carries over, new curves from the next trigger.

**A-F093 (confirmed, loop deliverable): `check_scene_xfade.py`.** Recomputes from the user's file; planted errors fail.

## 2026-12-17 (overnight), loop cycles A-H019–A-H022 (worker/critic, emulation only)

Owner priorities 7–10. From here the loop numbers new findings from A-F201 (A-F101–A-F200 stay reserved for unit
findings, owner 2026-12-17).

**A-F094 (confirmed, static; registration `likely`): the TrackUnit is a scene listener.** The scene switcher passes the
scene offset to each listener; the TrackUnit's listener (`0x1cc1c0` → `0x1c8634`) writes the new scene's volume, pan and
send, clamped (volume / send 0–127, pan −64…64), into its parameters with that sample offset, dropping any p-lock.
Mute is not written here; the track reads its scene's mute each block. Refutes A-H019's "no TrackUnit-level step".
Which code registers each TrackUnit with the switcher is not shown.

**A-F095 (confirmed, emulated): the track output across a scene change.** Real PlayerUnit inside the real track block
(pan, mute, fader, knob, output selectors) with the real switcher: fader, pan L/R and send each ramp linearly over 100
samples from the scene offset where the value changed, while the voice closes over 44 and swaps at offset + 44. No
crossfade, fade-in or dip. Bit-exact on six outputs: 290/290 grid cases, 30/30 held-out, critic 27/27 + 30/30.
Alternatives (no track ramp, 128-sample fade-in, 100-sample dip, constant-power pan, ramps from the swap point or block
start) fail.

**A-F096 (confirmed, emulated): mute is after the voice.** 128-sample fade out and in; the voice's state is identical
with and without mute; a per-scene mute applies at the next block. Whether MultiTrackUnit or the Sequencer skips a muted
track is not tested.

**A-F097 (confirmed, static): track-mix rows from the effects study re-derived** on the same app (stage order, offsets,
128-sample mute, the pan law), with small refinements to the call paths.

**A-F098 (confirmed, loop deliverable): `track_chain.py` / `check_track_chain.py`.** Planted errors fail.

**A-F099 (confirmed, static + emulated): the double step 0 in the PlayerUnit.** The second FULL's start request and
close request follow the same path as any retrigger; CLOSE = 44 is set only in the Amplifier constructor. A close
restarted while one is running keeps its stored step (no recompute).

**A-F100 (confirmed, emulated): the step-0 pre-echo reproduced.** FULL at (b, o) and (b + 1, 0): o ≤ 19 → a copy at
(b, o + 44), 20 − o frames at full gain, then a 44-frame close, main voice at (b + 1, 44), lead = lateness = 64 − o;
o = 20 → no copy; o ≥ 21 → no copy and the old voice's gain runs below zero to (o − 64)/44. The same for every shape,
pitch (−2400…+1200 cents) and velocity, so S-F063's 61–62 samples at lateness 50 is not produced by the player
(consistent with S-F065). Worker 252 + critic 312 cases; model and check with planted errors.

**A-F201 (confirmed, static): pads, MIDI notes and steps share one trigger path.** MIDI-in handles note-on (`0x90`),
note-off (`0x80`) and CC (`0xb0`); pad hits and note-ons call the realtime trigger handler, which builds a FULL step
(type 15) with optional velocity and pitch locks and enters the same latch `0x1565f8` as a sequenced FULL. Transport
stopped → offset 0 (`likely`). Notes 0–15 trigger track n without a channel compare.

**A-F202 (confirmed, emulated): the hand-over is source- and pitch-independent.** 540 cases (latch / pad / MIDI × shapes
× offsets × pitches × volumes): close from (b, o) over 44, new voice at (b, o + 44); critic held-out 18/18. Matches the
unit's 44.4 ± 1.3 (S-F061). The stretch engine's state carries into the new voice (≤ 1.2e-7 at 0 / +12 semitones, up
to 0.43 at −24); no old audio remains.

**A-F203 (confirmed, static + emulated): MIDI note → pitch.** Notes 0–15: track n at its pitch P. Notes 24–72: every
sample track on the channel at P + 100·s cents, s = n − 48 (OFF), 0 (RESMPL), clamp(n − 48, ±12) (M.TMP); then clamp
±2400 (OFF, RESMPL) or one fold by 1,200 (M.TMP). Notes 16–23 and 73–127 ignored. That trigger only; the track PITCH is
not written. 1,458/1,458 real triggers bit-exact. Against S-F059 (P = −24 st, OFF): the −24 floor, the +1 step at 49
and the cut-offs agree; the unit's +11.25 / +23.0 at notes 60 / 72 (code: +12 / +24) are not explained by this path.

**A-F204 (confirmed, loop deliverable): `note_pitch.py` / `check_note_pitch.py`.** Constants read from the app;
planted errors fail.

**A-F205 (confirmed, static): one PlayerUnit per sample track.** The track builder loops over 16 tracks (the count set
once at start-up) and constructs each with exactly one PlayerUnit (own manager, Amplifier, 16 readers). The sample
pointer changes only on a sample change or a scene swap, never on a trigger. Polyphony 1 per track.

**A-F206 (confirmed, static + emulated; scoped negative): no engine-wide voice cap or stealing.** The direct-call closure
of the trigger and render roots (224 functions) reaches the choke resolver (planted positive) but holds no voice count,
limit or load guard; every track is processed every block; no relevant strings. 236 indirect calls are unresolved.

**A-F207 (confirmed, emulated): tracks are independent.** 2–4 real PlayerUnits in one emulator, triggered together:
every track output equals its solo render (126/126 + 3/3); shared-object and shared-pool plants fail.

**A-F208 (confirmed, emulated): a trigger during a running close.** The last FULL in a block wins. If the Amplifier was
closing at the block start (previous offset ≥ 21), the new offset is ignored, the close restarts from frame 0 with the
stale step, the previous trigger's pending voice never starts, and the new voice starts at frame 44. Previous offset
20: the pending voice is dropped, new voice at o + 44. Worker 378/378 + 24/24, critic 144/144 held-out.

**A-F209 (confirmed, loop deliverable): `voice_alloc.py` / `check_voice_alloc.py` / `multitrack_rig.py`.** Planted
errors fail.

## 2026-12-18, physical unit, round 14 (LFO phase with COUNT IN; all settings restored)

**A-F174 — (unit) With COUNT IN = 1 BAR, the LFO resets at bar 1 (with the outgoing FA), not when PLAY is pressed.**
`likely` (physical-unit; one take); confirms A-F159's COUNT IN path, follows A-F173
- Track 16 (MIDI) LFO → CC1 PARAMETER 3 (CC #7, base 64), SINE, SPEED 21, DEPTH 63, Free mode, as in A-F173. The owner
  set UTILITY > COUNT IN from OFF to 1 BAR (the choices are 1 BAR and 2 BAR) and back to OFF afterwards. PLAY and STOP
  were pressed by the panel injector; the unit's MIDI OUT was recorded and the phase fitted in 0.3 s windows.
- PLAY was logged at 2.3–3.3 s into the capture. A screen grab about 1 s later showed PLAY lit with the position held at
  001:01:01 (counting in). The unit sent FA at 4.218 s.
- The fitted phase stayed at 0.283–0.284 cycles from 0.6 s to 4.0 s, across the PLAY press and the count-in. From 4.4 s
  it was 0.535–0.540 (the drift of the fitted period). The reset time this implies, 4.2185 s, is the FA time.
- So with COUNT IN on, the reset waits for bar 1 and coincides with the transport start sent on MIDI OUT. During the
  count-in the LFO runs on undisturbed (a reset at the press would have had to land within about 1 ms of a zero
  crossing to go unseen). This is the path A-F159 read from the code.
- **Settings file:** with COUNT IN back at OFF the settings md5 was the baseline again (only the file time changed). The
  file was not read while COUNT IN was on.
