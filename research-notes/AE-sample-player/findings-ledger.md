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
resampling (speed from tempo, pitch not offered); M.TMP = "master tempo", the FGPR engine, pitch independent of speed.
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
  drop (0.867). Strong support for the A-F007 gain law; the residual margin alone (1.2 dB) is weak.
- +12: at ratio 2 the engine is exact decimation, and no start phase fits; the unit `likely` has less content above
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
