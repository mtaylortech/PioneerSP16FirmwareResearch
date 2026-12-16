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
> **Status of every finding below: worker result, no critic review yet.**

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

**A-F005: The Scratch render (mode 0) is not a plain 4-point cubic.** With a unit impulse as the sample (E0 envelope,
volume index 100):
- ratio 1, 2 and 4 (0, +1200, +2400 cents): one non-zero output frame, value 0.764541 (the envelope gain at volume
  100), at frame start + 1 as in S-F050. No smoothing on integer positions, so **no anti-alias filtering when pitching
  up by whole octaves**.
- +700 cents: 16 non-zero frames; −700 and −1200 cents: 45–47 non-zero frames that ring and decay.
The code doubles the fractional position (`vadd.f64 d16, d16, d16` at `0xe0e90`), evaluates a cubic with constants
2 and 1/6 from `.bss 0xb82450` (filled by `0x12cd0`), then runs a second stage with coefficients at `[r4+0x70]+0x18…+0x30`.
Bit-exact model not built yet (A-H002 stays `testing`).

**A-F006: …and the extra stage is FIR, not IIR.** At −1200 cents (ratio 0.5) the impulse response is **exactly
symmetric**, 45 non-zero frames centred on the expected position (peak 0.541557 at the centre, ±1 0.375807, ±2
0.071311, ±3 −0.067435, decaying to ±22 9.3e-05), and the same 45-frame shape moves by two frames when the impulse
moves by one input sample. It starts 22 frames **before** the impulse's nominal position, so the engine reads ahead
of the play position. So: a linear-phase interpolation kernel spanning about ±11 input samples (the cubic with 1/6
constants is `likely` how the kernel table is interpolated between phases), not a recursive filter. This corrects
the IIR guess first written under A-F005. Kernel table address, cutoff law and the pitch-up case still open.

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
Connect's ADC, sub-sample start offset per take, ≈ 10 Hz AC coupling, 128-tap FIR) then held fixed; each take gets one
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

## 2026-12-16, publication check

**A-F016: where the fresh-state model still fails after a carried fraction.** `check_scratch.py` (full run:
ratio 7,350 cases, 0 mismatches; render 77 pitches, 288,904 frames, all bit-exact) repeats the A-F015 carry check
on 16 previous/next pitch pairs: 13,562 of 19,776 frames bit-exact, the same total as the experiment script. In 11
pairs only 0–10 frames of 1,236 differ (the tone sections and smoother). The rest fail almost completely: **every
pair whose next voice is at pitch 0** (1 of 1,236 frames each), and −7 → −12 semitones (0 of 1,236). In the
pitch-0 cases the engine's per-frame fraction table does not move by whole samples during the first blocks of the
new voice (for example 0.929 → 0.256 → 0.004 at the first three engine calls after a +7 voice), so the engine is
`likely` still gliding from the previous ratio. Ratio memory (+0x4c) and its smoothing are part of A-H016.
