# tools/player: sample-player models (firmware 1.60)

Models of the 1.60 sample player, documented in [docs/sample-player/](../../docs/sample-player/README.md). MIT,
like the rest of `tools/`. No firmware bytes: every constant is read at run time from **your own** 1.60
`EP085_Main_R` (SHA-256 `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`); the loader refuses any
other file.

| File | What |
|---|---|
| [scratch_engine.py](scratch_engine.py) | The TIME STRETCH OFF engine (`TimeStretchScratch`) as one persistent per-track object, with the PlayerUnit side around it: `load(app)`, `pitch_ratio(c, mode, cents)`, `Engine` (fraction, gain smoother, sections, rate fields; NEON flush-to-zero; forward and reverse; ratio-1 snap on the signed ratio), `Track` (stretch setter, voice start, per-block push, set-source, mode 0/1 and the switch back from mode 2), and `render(c, x, ratio, nframes, f0=0.0)` for one fresh voice (the old API, kept). Needs `numpy`. A-F007, A-F018, A-F021, A-F035–A-F038. |
| [verify/check_scratch.py](verify/check_scratch.py) | Runs the model against the real 1.60 routines in emulation: the stretch setter's pitch and speed laws (`ratio`), the engine output of a fresh voice (`render`), the carried fraction between voices (`carry`, report only) and whole voice sequences with the persistent `Track` (`sequence`, seed 20261216 plus RELEASE sequences; `--plant` applies a deliberate model error that must fail). |
| [region_loop.py](region_loop.py) | Start, end (start + length), loop start and loop on/off for a TIME STRETCH OFF voice played forward: the PPM voice-parameter law (0x15edec), the loop setup (0x166b04, loops shorter than 128 frames are disabled), the wrap in the position table (0xde7bc: I >= end -> loop start, fraction carried, no crossfade), the block split at a wrap with its fraction-index quirk (0xe0d10), and the loop-off end (0x1664a0 zero fill after the frame that sits exactly on the end, then 0x167710 voice off). Reverse (A-H008): the voice starts at the end point, the reverse loop is [start, PU+0x168) with PU+0x168 = max(min(start + end - loop start, sample length), 0x80), the wrap I < start -> PU+0x168 - 1 (fraction carried), the loop-off end at the start point, the position rewrite below frame 0 (0x167890) and a mid-voice reverse toggle (`set_reverse`). `Player(c, vol, sample_len)`: `set_pitch`, `trigger(..., rev=)`, `set_reverse`, `block`. Needs `numpy` and scratch_engine.py. A-H007, A-H008. |
| [verify/check_p12_carry.py](verify/check_p12_carry.py) | Predicts the unit's +12 take's carried read fraction (A-F015) from the voices before it (pitch 0, then +7, each to its natural end, 16,439-frame sample) with the real 1.60 PlayerUnit in emulation and with `region_loop.Player`; both must agree (0.330793619). `--sweep` lists the prediction for every in-block start offset of the +7 hit. |
| [verify/check_region_loop.py](verify/check_region_loop.py) | Runs region_loop.Player against the real 1.60 PlayerUnit + PPM + Scratch in emulation (PlayerUnit output, L and R, raw float32 bits) over a grid of region edge cases, random cases (seed 20261216) and a retrigger after the end, plus reverse voices (grid, random cases seed 20261217, reverse/forward retriggers, mid-voice toggles through 0x165a2c); `--alt wrap_to_start\|frac_reset\|end_inclusive\|xfade\|own_fraction\|rev_first_end_minus1\|rev_wrap_hi\|rev_fwd_region\|mirror\|no_neg_wrap`, `--plant` (end off by one) and `--plant-rev` (reverse wrap bound off by one) must FAIL; `--reverse-only` / `--forward-only`. |
| [envelope.py](envelope.py) | The Amplifier envelope (A-H009): attack / hold / release, eCurveSetting 0 Linear / non-zero Curve (attack 1-(1-d)^3, release d^3, in double), finite hold whose counter also counts attack frames, index 127 = infinite hold / infinite release, volume index gain (0x3492f8). Extends tools/seq/voice_trigger.py (`Amp`, `Player`, `run(env, sched, nblk)`); env adds `hold`, `acurve`, `rcurve`. |
| [envelope_tables.py](envelope_tables.py) | Writes the envelope-time and volume tables (index -> samples / ms; index -> gain) from your app after checking them against closed forms (docstring). |
| [verify/check_envelope.py](verify/check_envelope.py) | Runs envelope.run against the real 1.60 PlayerUnit in emulation (raw float32 bits, every frame, L and R), 39 cases + 12 pre-registered held-out cases, static instruction assertions, five alternative laws that must fail; `--plant a\|b\|c` (curves swapped, hold one short, volume segment boundary moved) must exit 1; `--quick`, `--no-heldout`. |
| [volume.py](volume.py) | The volume input of the Amplifier (A-H010): "velocity" is the volume index `PU+0x19c`; lock 4 replaces it for one trigger on trigger types with bit 2 (or bit 0 with retrigger mode); clamp(volume + LFO term, 0, 127) latched at the Amplifier trigger. Reuses envelope.py's volume law and stages. |
| [verify/check_volume.py](verify/check_volume.py) | Static instruction assertions plus 78 emulated cases (volume indices −1000…1000, LFO values, a lock grid, deferred-trigger gate cases, 6 held-out) against the real PlayerUnit, PPM and Amplifier; four alternative laws must fail; `--plant a\|b\|c\|d` must exit 1. |
| [glide.py](glide.py) | Glide on a sample track (A-H011): there is none in 1.60. "Glide" (CC 5 / CC 65) exists only in the MIDI-CC name lists for MIDI-track CC output and as the MULTI MODE FILTER effect parameter; MIDI-in CC 5 has no handler, CC 65 goes to an effect parameter. A trigger's pitch reaches the Scratch engine at once (voice start via PU+0x170 -> 0x1648d4, or live on a type-8 pitch lock); the rate push always uses flag 1, so the engine's 512-frame rate smoother 0xde63c never engages in mode 0. `Player(c, glide=None)` drives scratch_engine.Track through these paths; `GLIDES` holds the rejected alternatives. |
| [verify/check_glide.py](verify/check_glide.py) | Static assertions recomputed from your app (glide strings not referenced by PlayerUnit/TimeStretch code, with a positive control; MIDI-in CC table: no CC 5, CC 65 -> effect slot; flag-1 push), the 0x1648d4 law (-2600..+2600 cents), and fixed + random held-out trigger sequences in emulation: no 0xde63c ramp, no CC-table reads (read-hook control on the SEMI table), output unchanged with the CC entries at 0xff, glide.Player bit-exact (L and R). A forced flag-0 state is the positive control. `--plant ratio512\|cents_linear\|ratio_linear\|one_pole\|per_block\|late_block\|start_prev` must FAIL. |
| [lfo.py](lfo.py) | The track LFO (A-F065–A-F074): `LfoProcessor` per block (speed, sync, depth, phase, type, Trigger / Free / Sample & Hold, retrigger, lifecycle receivers, setWaveform) on the shared oscillator re-stated from [tools/fx/osc.py](../fx/osc.py) (uses [tools/fx/crmath.py](../fx/crmath.py) for correctly rounded sin/cos), plus the destination laws (PlayerUnit pitch and volume, mixer fader / pan / knob, effects, MIDI). Constants and tables (SEMI/CENT, the oscillator random table, the SYNC fractions built by `.init_array`) are read from your file. |
| [verify/check_lfo.py](verify/check_lfo.py) | Runs lfo.py against the real 1.60 `LfoProcessor`, PPM listener and PlayerUnit in emulation: static assertions, the value per block over the setting grid and events, lifecycle sequences, non-player destinations, alternative laws that must fail and `processMono` direct; `--plant waveidx\|speed1\|noretrig\|depthsign\|bypass\|wf_keep\|…` must exit 1. Uses the rigs in [verify/rig/](verify/rig/) (`lfo_rig.py`, `lfo_rig2.py`). One run takes about 3 GB of memory. |
| [choke.py](choke.py) | Choke groups (A-F075–A-F078): the resolver (lowest triggering track of a group wins, the others are stopped) and the 44-sample Amplifier close from block frame 0, on top of envelope.py. |
| [verify/check_choke.py](verify/check_choke.py) | Runs choke.py against the real resolver, setter, stop and three PlayerUnit/PPM pairs in emulation: static assertions, 39 cases plus 24 held-out (frozen seeds), 3,000 random resolver configurations; `--plant a\|b\|c` (close 43, different groups choke, group −1 chokes) must exit 1. |
| [scratch_persistent.py](scratch_persistent.py) | The same engine as one persistent object per track, as reviewed by the worker/critic loop: NEON flush-to-zero, the state kept between voices (fraction, gain `G`, last ratio, section states; a trigger resets only the read position), the ratio-1 snap on the signed ratio (A-F018, A-F035), reverse (A-F021) and the RESMPL speed law `speed_mode1(tempo, bpm)` (A-F020). `load(app)`, `ratio_mode0(c, cents)`, `Engine(c)` with `new_voice(start)` and `render_call(xs, ratio, n)`. Stereo. |
| [verify/check_resmpl.py](verify/check_resmpl.py) | Runs `scratch_persistent.py` against the real 1.60 engine in emulation: voice pairs on one track at TIME STRETCH OFF (`carry`) and RESMPL voices at tempo/BPM settings, forward and reverse (`resmpl`), and RESMPL voice pairs that switch direction into speed 1.0 (`pairs`), with failing alternatives that must not match. |
| [fgpr_engine.py](fgpr_engine.py), [fgpr_inner.py](fgpr_inner.py), [fgpr_output.py](fgpr_output.py) | The M.TMP engine (`TimeStretchFGPR`, A-F022–A-F031): the speed-to-stretch mapping and per-interval parameters, the inner time-domain splice stretcher, and the output stage (scale, anti-alias biquad, linear resampler, post filter). The anti-alias table at `0x835508` and two floats at `0xdbaf4`/`0xdbaf8` are read from your file. |
| [verify/check_fgpr.py](verify/check_fgpr.py) | Runs the FGPR model against the real 1.60 FGPR render in emulation, block by block from voice start, at constant settings, a mid-voice speed and pitch change, and a ratio schedule that crosses 1.0, with failing alternatives and planted errors. |
| [verify/rig/](verify/rig/) | `lfo_rig.py` and `lfo_rig2.py`: the real `LfoProcessor` on the tools/seq/verify emulator, with fake TrackUnit, effect-processor and MIDI formatter objects (used by check_lfo.py). The other files are wrappers around the published [tools/seq/verify](../seq/verify/) `PlayerRig` used by check_resmpl.py and check_fgpr.py: observation hooks, the tempo/BPM and reverse inputs, and the `.init_array` entry `0x1229c` (the FGPR constants) run before the rig is built. |

## Use the model

```python
import scratch_engine as SE
C = SE.load("/path/to/EP085_Main_R")
cents, ratio = SE.pitch_ratio(C, 0, 700)            # TIME STRETCH OFF, +7 semitones
out = SE.render(C, lambda j: x[j] if 0 <= j < len(x) else 0.0, ratio, 1000)
```

`render` returns one channel of float32 frames from the engine's output, before the envelope. Multiply by the
`Amplifier` gain from [tools/seq/voice_trigger.py](../seq/voice_trigger.py) (0.764541 at volume index 100 with no
envelope) to get the PlayerUnit's output. For voice sequences on one track use `Track`; for start, end and loop use
`region_loop.Player` (forward and reverse, OFF mode). Not modelled: a retrigger while a reversed voice sounds, the Scratch engine's blocks during
M.TMP voices (only the section reset on the switch back is modelled), pitch reaching the PlayerUnit by paths other
than the stretch setter (voice pitch `+0x170`, LFO), and the setter's path from other threads.

**Changed 2026-12-16.** `scratch_engine.py` was the simpler fresh-voice model without flush-to-zero. It is now the
loop's persistent model (A-H016), which flushes denormals as the NEON code does; `render()` keeps its arguments, and
its output now also matches on quiet and decaying signals. `scratch_persistent.py` (next section) is an
independent engine-only version of the same object, used by `check_resmpl.py`; both test the snap on the signed
ratio.

## The persistent Scratch model and RESMPL

```python
import scratch_persistent as SP
C = SP.load("/path/to/EP085_Main_R")
e = SP.Engine(C)                                     # one per track
xs = (lambda j: xL[j] if 0 <= j < len(xL) else 0.0, lambda j: xR[j] if 0 <= j < len(xR) else 0.0)
e.new_voice(0)                                       # trigger: read position 0, other state carried
L, R = e.render_call(xs, SP.ratio_mode0(C, 700), 64) # TIME STRETCH OFF, +7 semitones, one 64-frame block
v = SP.speed_mode1(150.0, 120.0)                     # RESMPL: project tempo 150 on a 120 BPM sample -> 1.25
e.new_voice(len(xL)); L, R = e.render_call(xs, -v, 64)   # reverse: start at the end, negative ratio
```

In the real engine the first call after a trigger may be shorter than 64 frames (the voice starts inside the
block); the check follows the engine's own call sizes. RESMPL ignores the track pitch (A-F020). Scope, as reviewed:
one ratio per engine call, no loop wrap, reverse not reaching the sample start, output before the `Amplifier`.

## The M.TMP (FGPR) model

`fgpr_engine.Engine` is a literal translation of the 1.60 routines and works on the same memory layout as the real
object. Its start state is the FGPR object and its inner stretcher as they are at the first render call of a
voice; `check_fgpr.py` reads that state from the emulator at run time (no memory image is stored in this
repository), then feeds the model only the sample data, the speed pushed each block and the pitch ratio. Building
the start state from scratch, without the emulator, is not modelled yet; nor are reverse, the coefficient load of
`0xdba20`, or the branches of `0xd0b98` the check does not reach (they raise an exception). The parameters chosen
per stretch interval (`fgpr_inner.Inner.T1430`) are instruction immediates of `0xd1430`, written as numbers in the
same way as the clamp bounds elsewhere; the two scale factors `32767` and `1/32767` are values the static
initialiser `0x1229c` computes. No firmware data array is copied into these files.

## Run the checks

The checks use the emulation rig in [tools/seq/verify](../seq/verify/) and needs the same inputs (your app file
and the target libraries, see [tools/seq/README.md](../seq/README.md)) and the same packages
(`tools/seq/verify/requirements.txt`, plus `numpy`). From the repository root:

```
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_scratch.py --quick
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_resmpl.py --quick
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_fgpr.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_region_loop.py --quick
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_envelope.py --quick
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_volume.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_glide.py --quick
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_lfo.py --quick
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_choke.py
```

Run them one or two at a time: `check_lfo.py` alone peaks at about 3 GB of memory.

Each prints `PASS` and exits 0, or prints `FAIL` and exits 1. The outputs below are from runs on 2026-12-16.

### check_scratch.py

Replaced 2026-12-16 with the loop's version, which adds `sequence` (the persistent `Track`). The full run took
about 80 seconds. A `--quick` run on 2026-12-16 printed:

```
ratio : 836 cases, 0 mismatches (4 outside the tables, not modelled)
render: 25 pitches, 36200 frames, 36200 bit-exact 
carry :   700 ->  1200 cents  carried fraction 0.991233  exact 1230/1236
carry :   700 ->   700 cents  carried fraction 0.991233  exact 1226/1236
carry :   700 ->     0 cents  carried fraction 0.929281  exact 1093/1236
carry :   700 -> -1200 cents  carried fraction 0.991233  exact 1234/1236
carry :   333 ->  1200 cents  carried fraction 0.235367  exact 1234/1236
carry :   333 ->   700 cents  carried fraction 0.235367  exact 1236/1236
carry : 6 previous/next pairs, 7253 of 7416 frames bit-exact with fresh filter state (report only)
carry : the rest differ because the engine keeps more state than the read fraction (A-F016, A-F018); the persistent model is checked by 'sequence'
sequence: seed 20261216, 11 sequences (11 all bit-exact), 86968 samples, 86968 bit-exact 
PASS
```

A full run the same day printed (the 16 per-pair `carry` lines omitted):

```
ratio : 7350 cases, 0 mismatches (15 outside the tables, not modelled)
render: 77 pitches, 288904 frames, 288904 bit-exact 
carry : 16 previous/next pairs, 17963 of 19776 frames bit-exact with fresh filter state (report only)
carry : the rest differ because the engine keeps more state than the read fraction (A-F016, A-F018); the persistent model is checked by 'sequence'
sequence: seed 20261216, 26 sequences (26 all bit-exact), 315280 samples, 315280 bit-exact 
PASS
```

The `carry` lines are a report, not a pass/fail test: they score a fresh-state engine against the carried state,
and the frames that differ are the state the engine keeps beyond the read fraction (the ratio-1 snap and the
carried gain `G`, A-F016, A-F018). The pitch is applied: a setter call made while the previous voice sounds is
parked and applied at the trigger (A-F015). The persistent state is what `sequence` checks, and it must be
bit-exact.

### check_resmpl.py

**Fixed 2026-12-16.** Until then the model tested the ratio-1 snap on |ratio|. The loop found that 1.60 tests the
signed ratio, so a reverse voice at ratio −1 is never snapped (A-F035). The `pairs` part was added to catch that: the
old version gets 25,248 of its 30,192 samples right.

`--quick` runs 4 voice pairs, 9 RESMPL settings on one signal and 3 direction-switching pairs, in about 15 seconds;
the full run (16 pairs; impulse, sine and noise at 14 settings, 4 of them drawn at random; 6 direction pairs) takes
about a minute. `--quick`:

```
carry :   700 ->     0 cents  7208/7208 bit-exact
carry :   700 ->  1200 cents  7208/7208 bit-exact
carry :  -700 -> -1200 cents  7208/7208 bit-exact
carry :   333 ->   700 cents  7208/7208 bit-exact
carry : 4 pairs, 28832 of 28832 engine samples (L+R) bit-exact; alternatives: no snap 26360, fresh second voice 21129
resmpl: 1 signals x 9 tempo/BPM/reverse settings, 33768 of 33768 engine samples (L+R) bit-exact 
resmpl: alternatives: BPM/tempo inverted 3752, M.TMP clamp 15008 (must be below 33768)
pairs : speed 1.25      fwd -> 1.0 rev  5032/5032 bit-exact
pairs : speed 0.810833  fwd -> 1.0 rev  5032/5032 bit-exact
pairs : speed 1.25      rev -> 1.0 fwd  5032/5032 bit-exact
pairs : 3 pairs, 15096 of 15096 engine samples (L+R) bit-exact; alternative: snap on |ratio| 12624
PASS
```

Full run (the 16 per-pair `carry` lines, each `7208/7208 bit-exact`, omitted):

```
carry : 16 pairs, 115328 of 115328 engine samples (L+R) bit-exact; alternatives: no snap 105440, fresh second voice 84586
resmpl: 3 signals x 14 tempo/BPM/reverse settings, 157584 of 157584 engine samples (L+R) bit-exact 
resmpl: alternatives: BPM/tempo inverted 59053, M.TMP clamp 94514 (must be below 157584)
pairs : speed 1.25      fwd -> 1.0 rev  5032/5032 bit-exact
pairs : speed 0.810833  fwd -> 1.0 rev  5032/5032 bit-exact
pairs : speed 1.25      rev -> 1.0 fwd  5032/5032 bit-exact
pairs : speed 0.514167  rev -> 1.0 rev  5032/5032 bit-exact
pairs : speed 1.25      fwd -> 1.0 fwd  5032/5032 bit-exact
pairs : speed 1.66667   rev -> 1.0 fwd  5032/5032 bit-exact
pairs : 6 pairs, 30192 of 30192 engine samples (L+R) bit-exact; alternative: snap on |ratio| 25248
PASS
```

The `700 -> 0` pair is the one the fresh-state check above gets 1 frame of 1236 right; with the carried state and
the ratio-1 snap it is exact. The alternatives are scored on the same emulated output and must not be exact.

### check_fgpr.py

No `--quick`; it takes about 2 minutes (300 blocks of 64 frames per case). Each `ok` line is one voice; the
indented `FAILING` and `PLANT` lines are deliberately wrong models, where `ok` means they did not match:

```
ok   speed2.0 c0 (t2) / impulse                                 exact 19156/19156 max|err| 0 first -
ok   speed2.0 c0 (t2) / sine                                    exact 19156/19156 max|err| 0 first -
ok   speed2.0 c0 (t2) / noise                                   exact 19156/19156 max|err| 0 first -
ok      FAILING fixed +-seg jump                                exact 7681/19156 max|err| 1.04 first {'blk': 120, 'frame': 45}
ok      FAILING fixed segment idx                               exact 10945/19156 max|err| 1.1 first {'blk': 171, 'frame': 45}
ok   speed2.0 c0 (t2) / drums                                   exact 19156/19156 max|err| 0 first -
ok   speed0.5 c0 (t0.5, A-F024) / impulse                       exact 19156/19156 max|err| 0 first -
ok   speed0.5 c0 (t0.5, A-F024) / sine                          exact 19156/19156 max|err| 0 first -
ok   speed0.5 c0 (t0.5, A-F024) / noise                         exact 19156/19156 max|err| 0 first -
ok      FAILING fixed +-seg jump                                exact 6373/19156 max|err| 1.23 first {'blk': 80, 'frame': 45}
ok      FAILING fixed segment idx                               exact 5737/19156 max|err| 1.13 first {'blk': 80, 'frame': 45}
ok   speed0.5 c0 (t0.5, A-F024) / drums                         exact 19156/19156 max|err| 0 first -
ok   speed1.0 c+700 (t0.67 r1.5) / impulse                      exact 19156/19156 max|err| 0 first -
ok   speed1.0 c+700 (t0.67 r1.5) / sine                         exact 19156/19156 max|err| 0 first -
ok   speed1.0 c+700 (t0.67 r1.5) / noise                        exact 19156/19156 max|err| 0 first -
ok   speed1.0 c+700 (t0.67 r1.5) / drums                        exact 19156/19156 max|err| 0 first -
ok   speed1.5 c-500 (t2.0 r0.75) / impulse                      exact 19156/19156 max|err| 0 first -
ok   speed1.5 c-500 (t2.0 r0.75) / sine                         exact 19156/19156 max|err| 0 first -
ok   speed1.5 c-500 (t2.0 r0.75) / noise                        exact 19156/19156 max|err| 0 first -
ok   speed1.5 c-500 (t2.0 r0.75) / drums                        exact 19156/19156 max|err| 0 first -
ok   HELDOUT speed1.25 c-200 (t1.40 r0.89) / impulse            exact 19156/19156 max|err| 0 first -
ok   HELDOUT speed1.25 c-200 (t1.40 r0.89) / sine               exact 19156/19156 max|err| 0 first -
ok   HELDOUT speed1.25 c-200 (t1.40 r0.89) / noise              exact 19156/19156 max|err| 0 first -
ok   HELDOUT speed1.25 c-200 (t1.40 r0.89) / drums              exact 19156/19156 max|err| 0 first -
ok   EVENT speed 1.5->0.7 @120, cents -300->+300 @200 / drums   exact 19156/19156 max|err| 0 first -
ok   EVENT speed 1.5->0.7 @120, cents -300->+300 @200 / noise   exact 19156/19156 max|err| 0 first -
ok   RATIO SCHEDULE [-300, 700, 200, -500, 0, 1000, -1100, 450, -50, 1200] / noise exact 19156/19156 max|err| 0 first -
ok      PLANT AA table index +1                                 exact 9341/19156 max|err| 0.746 first {'blk': 30, 'frame': 1}
ok      PLANT AA ramp step 1/(n+1)                              exact 18582/19156 max|err| 0.00646 first {'blk': 30, 'frame': 1}
ok      PLANT ce554 only if ratio < 1                           exact 17196/19156 max|err| 0.186 first {'blk': 120, 'frame': 0}
ok   RATIO SCHEDULE [-300, 700, 200, -500, 0, 1000, -1100, 450, -50, 1200] / drums exact 19156/19156 max|err| 0 first -
ok      PLANT AA table index +1                                 exact 9323/19156 max|err| 0.000298 first {'blk': 30, 'frame': 1}
ok      PLANT AA ramp step 1/(n+1)                              exact 18578/19156 max|err| 0.000736 first {'blk': 30, 'frame': 1}
ok      PLANT ce554 only if ratio < 1                           exact 17220/19156 max|err| 4.42e-07 first {'blk': 120, 'frame': 0}
PASS
```

The `EVENT` and `RATIO SCHEDULE` pitch changes are made by overriding the arguments of the manager's pitch setter
`0xdf098` per block, because the rig has no control for a live pitch change; the speed change is a real tempo
change through the rig's tempo input. The stretch worker threads do not run in the rig (A-F004).

### check_region_loop.py

Extended 2026-12-16 with reverse voices (A-F048–A-F052). `--quick` runs 75 cases (about a minute); the full run
151 cases (74 forward, 77 reverse; about 95 seconds). On 2026-12-16 `--quick` printed

```
region: 75 cases (75 bit-exact), 440576 samples, 440576 bit-exact
PASS
```

and the full run

```
region: 151 cases (151 bit-exact), 958848 samples, 958848 bit-exact
PASS
```

With `--quick --plant` (the end point off by one) and `--quick --plant-rev` (the reverse wrap bound off by one) it
printed `FAIL`, as it must:

```
region: 75 cases (14 bit-exact), 440576 samples, 137211 bit-exact [model variant: {'end_off_by': 1}]
FAIL
region: 75 cases (54 bit-exact), 440576 samples, 321983 bit-exact [model variant: {'rev_bound_le': True}]
FAIL
```

It does not catch a voice stopped at position < start instead of ≤ start, or a reverse toggle that does not
disable the loop (A-F052).

Stand-ins as below; in addition the rig clears the output block before each render, so what the real caller leaves
in blocks the voice does not write is not checked (A-F046).

### check_envelope.py

`--quick` runs the 16 development cases without the 12 held-out cases, in about 50 seconds; the full run has 51
cases. On 2026-12-16 `--quick` printed (the 16 per-case lines, each `bit-exact`, omitted):

```
== S static (81 instruction assertions)
  ok    S: 81 instruction assertions, 0 mismatches
  ok    S: scales 0x3488d0/0x348c40/0x348fb8 = 5512.5 (44100/8)
  ok    S: index ranges 0x348878 / 0x348f64 -> (0, 128): idx = rint(norm*127)
  ok    S: Amplifier +0x134 literal 0x3cba2e8c (movw/movt above) == f32(1/44)
  derived: attack idx 0/1/64/127 -> N = [1, 277, 49613, 352801]; hold idx 0/1/126 -> H = [1, 277, 352801]; release idx 0/1/126 -> R = [44, 276, 352800]
  ok    S: volume(100) = 0x3f43b8ee (A-F005/A-F008 PU factor 0x3f43b8ee)
  ok    held-out case list digest 918bb154e25dd3b2 (pre-registered in the A-H009 HANDOFF)
== E emulation: 16 cases
  (51 s)
== ALT alternative laws on the same emulator output (each must fail on >= 1 case)
  ok    ALT attack/release cube in f32       fails on 7 / 16 cases
  ok    ALT linear in dB (60 dB)             fails on 7 / 16 cases
  ok    ALT square law                       fails on 7 / 16 cases
  ok    ALT f32 ramp accumulation            fails on 15 / 16 cases
  ok    ALT hold counted from hold start     fails on 10 / 16 cases
RESULT: PASS (0 failures)
```

With `--plant a` (attack and release curve settings swapped) 15 cases fail and it exits 1. Known weakness: a
norm → index rounding by floor instead of round-half-even passes, because every test norm is a multiple of 1/127
(A-F057).

### check_volume.py

No `--quick`; about 7 seconds. On 2026-12-16 (the 78 per-case lines, each `bit-exact`, omitted):

```
== S static (52 instruction assertions)
  ok    S: 52 instruction assertions, 0 mismatches
  ok    S: 0x1642ac scale literal 0x16434c = 127.0
  ok    S: string 0x84b300 = 'void PlayerUnit::setVelocityNorm_lfo(float)'
  ok    S: string 0x84b330 = 'int PlayerUnit::Lfo2velo(int)'
  ok    S: string 0x84b6c0 = '*ZN10PlayerUnit17setVelocity_PUnitEiE4Task'
  ok    held-out case list digest b557d6f8712439c7 (frozen in the A-H010 experiment)
== E emulation: 78 cases (6 held-out)
  ok    W: writers of PU+0x19c/PU+0xd4/Amp+0x80/Amp+0xb8 seen: ['0x1641f8', '0x1642a4', '0x164300', '0x167ac8', '0xc9814']
  (6 s)
== ALT alternative laws on the same emulator output (each must fail on >= 1 case)
  ok    ALT volume read every block (not latched)    fails on 4 / 78 cases
  ok    ALT no clamp on the sum                      fails on 9 / 78 cases
  ok    ALT lock multiplies the track volume         fails on 21 / 78 cases
  ok    ALT LFO term ignored                         fails on 20 / 78 cases
  ok    V: bVelocityEffective (AmpEnvelopeData +0x45) 0 vs 1: emulator output bit-identical
  ok    V: setVelocity_PUnit / 0x1642a4 before a trigger is overwritten by the trigger-apply (== default_100)
RESULT: PASS (0 failures)
```

With `--plant a` (clamp 0…126) 16 cases fail and it exits 1.

### check_glide.py

A negative result: the check shows that nothing ramps the pitch, with a forced positive control that does.
`--quick` on 2026-12-16:

```
static: strings 25 matched, 0 referenced from PlayerUnit/TimeStretch code (control found: True); MIDI-in CC table 36 entries, CC5 None, CC65 0x14556c -> 0x144730; Scratch push 'mov r2, #1' / setter ['str r1, [r0, #0x40]', 'strne r1, [r0, #0x44]'] -> ok
law   : 0x1648d4 mode 0, 743 cents values, 0 mismatches vs pitch_ratio
scen  : 14 scenarios (4 held-out), 35120 samples, 35120 bit-exact, 0 scenarios failing; ramp calls 0; CC-table reads 0; PU output identical with CC entries at 0xff: True
hook  : read-hook control: SEMI table (0x84a2d8) reads seen in every scenario: True (min 18)
ctrl  : up_pad        forced flag-0 state at the pitch change: 1 ramp call(s), output differs True, model 2472/2472, cents_linear 1378, one_pole 1478 -> ok
ctrl  : jump_up_2500  forced flag-0 state at the pitch change: 1 ramp call(s), output differs True, model 2472/2472, cents_linear 52, one_pole 404 -> ok
ctrl  : live_type8    forced flag-0 state at the pitch change: 1 ramp call(s), output differs True, model 2472/2472, cents_linear 1145, one_pole 1561 -> ok
PASS
```

With `--quick --plant late_block` (the new pitch one block late) 5 of 14 scenarios fail and it exits 1. The
sub-check "PU output identical with CC entries at 0xff" cannot fail (nothing reads those entries) and carries no
weight (critic note, A-F064).

### check_lfo.py

`--quick` took 74 seconds on 2026-12-16 and printed 124 `ok` lines (omitted here) under these sections:

```
S static
E1 LfoProcessor value per block
L lifecycle: setWaveform mid-run, +0x169 re-init, +0x168 re-read, message-box setters (fields + osc state every block)
N non-player destinations
ALT alternative laws (each must fail)
ALT part 2 alternatives (each must fail)
P processMono 0x1025d4 direct
E2 player side (real PPM listener 0x156ca4 + PlayerUnit)
RESULT: 0 failed checks
```

With `--quick --plant depthsign` (depth sign inverted) it printed

```
  FAIL  E1 181 cases (22680 blocks): 181 with a mismatch
  FAIL  L1 type change through the real setter: 42 cases (5052 blocks): 42 with a mismatch
  FAIL  L2/L3/M re-init / re-read / message-box sequences: 20 cases (2950 blocks): 20 with a mismatch
plant depthsign (depth sign inverted): caught
```

and exited 1. The full run (without `--quick`) adds the held-out sets; `--frozen FILE` compares them with hashes frozen before
the model ran (the files stay with the research loop).

### check_choke.py

No `--quick`; about 9 seconds. On 2026-12-16 (the per-case `ok` lines omitted):

```
== S static (84 instructions, 8 words, 3 strings)
  ok    S: choke path assertions, 0 mismatches
  ok    S: direct callers of 0x1c3d38 = ['0x1915c0'] (control: setter body has 8 callers)
  ok    S: no data word equals 0x1c3d38 (0); control 0x1c9f34 found at ['0x864da0']
  ok    S: TU+0x618 accesses in 0x1c9000..0x1cf000 only in setter / ctors / getter: ['0x1c9e2c', '0x1cceb0', '0x1cdb18', '0x1ce90c']
  ok    R: real resolver 0x1c3d38 vs choke.resolve on 3000 random configurations (list, order, stop offset 0 and flag false), 0 mismatches
  ok    G: real setter 0x1c9e2c, requested -12..13 -> TU+0x618 / TrackData+0x2c = clamp(v, -1, 7), 0 bad []
== E cases 39, held-out 24 (held-out case digest 5bf50d14e373979b962734825ca4b922d2d2114ddd4a845ec659f6426ac28d76)
  note  signed-zero-only frames (model -0.0 where the app gives +0.0 or vice versa; magnitudes equal): 79 in [('c3d_retrig_after', {1: [373]}), ('heldout_230013_5', {1: [415, 416, 417, 418, 419, 420, 421, 422, 423, 424, 425, 426, 427]}), ('heldout_230014_4', {0: [290, 291, 292, 293, 294, 295, 296, 297, 298, 299], 1: [673, 674, 675, 676, 677, 678, 679, 680, 681, 682, 683]}), ('heldout_230015_2', {0: [334, 335, 336, 337, 338, 339, 340, 341, 342, 343, 344, 345, 346, 347, 348, 349, 350, 351, 352, 353, 354, 355, 356, 357, 358, 359, 360, 361, 362, 363, 364, 365, 366, 367, 368, 369, 370, 371, 372, 373, 374, 375, 376, 377]})]
        known: the last frame of a 44-frame close that starts from an idle Amplifier whose residual gain crosses zero (retrigger after a choke); the real gain is the same -2.19e-16 (A-H013 probe), cause not established
  ok    ALT hard_cut_at_step       fails on 37 / 63 cases
  ok    ALT own_release_at_step    fails on 37 / 63 cases
  ok    ALT own_release_at_0       fails on 37 / 63 cases
  ok    ALT close43                fails on 63 / 63 cases
  ok    ALT close45                fails on 63 / 63 cases
  ok    ALT close_at_step          fails on 28 / 63 cases
  ok    ALT hard_cut_at_0          fails on 37 / 63 cases
== 95488 frames compared, 8.6 s
RESULT: PASS (0 failures)
```

With `--plant a` (a 43-sample close) every case fails and it exits 1. The `note` line is a known difference: 79
frames where model and firmware give zeros of opposite sign.

**Rig stand-ins, for all checks** (from the `seq/verify` rig): a reader that serves float32 frames of a 44,100-frame
test signal, the PlaybackData and envelope settings objects, a tempo provider with a fixed value per block, a
zeroed task box, a bump allocator and thread stubs (single thread), 64 frames per block at 44.1 kHz.
