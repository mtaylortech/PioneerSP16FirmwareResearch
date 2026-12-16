# tools/player: sample-player models (firmware 1.60)

Models of the 1.60 sample player, documented in [docs/sample-player/](../../docs/sample-player/README.md). MIT,
like the rest of `tools/`. No firmware bytes: every constant is read at run time from **your own** 1.60
`EP085_Main_R` (SHA-256 `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`); the loader refuses any
other file.

| File | What |
|---|---|
| [scratch_engine.py](scratch_engine.py) | The TIME STRETCH OFF engine (`TimeStretchScratch`): `load(app)`, `pitch_ratio(c, mode, cents)`, `render(c, x, ratio, nframes, f0=0.0)`. Needs `numpy`. Bit-exact for a fresh voice at a constant pitch, forward play, on the white-noise check (A-F007). It does not yet flush denormals to zero as the 1.60 NEON code does, so quiet or decaying signals (impulses, sine tails) can differ; see below. `f0` is the read fraction carried over from the track's previous voice (A-F015). |
| [verify/check_scratch.py](verify/check_scratch.py) | Runs the model against the real 1.60 routines in emulation: the stretch setter's pitch and speed laws (`ratio`), the engine output (`render`) and the carried fraction between voices (`carry`). |
| [scratch_persistent.py](scratch_persistent.py) | The same engine as one persistent object per track, as reviewed by the worker/critic loop: NEON flush-to-zero, the state kept between voices (fraction, gain `G`, last ratio, section states; a trigger resets only the read position), the ratio-1 snap on the signed ratio (A-F018, A-F035), reverse (A-F021) and the RESMPL speed law `speed_mode1(tempo, bpm)` (A-F020). `load(app)`, `ratio_mode0(c, cents)`, `Engine(c)` with `new_voice(start)` and `render_call(xs, ratio, n)`. Stereo. |
| [verify/check_resmpl.py](verify/check_resmpl.py) | Runs `scratch_persistent.py` against the real 1.60 engine in emulation: voice pairs on one track at TIME STRETCH OFF (`carry`) and RESMPL voices at tempo/BPM settings, forward and reverse (`resmpl`), and RESMPL voice pairs that switch direction into speed 1.0 (`pairs`), with failing alternatives that must not match. |
| [fgpr_engine.py](fgpr_engine.py), [fgpr_inner.py](fgpr_inner.py), [fgpr_output.py](fgpr_output.py) | The M.TMP engine (`TimeStretchFGPR`, A-F022–A-F031): the speed-to-stretch mapping and per-interval parameters, the inner time-domain splice stretcher, and the output stage (scale, anti-alias biquad, linear resampler, post filter). The anti-alias table at `0x835508` and two floats at `0xdbaf4`/`0xdbaf8` are read from your file. |
| [verify/check_fgpr.py](verify/check_fgpr.py) | Runs the FGPR model against the real 1.60 FGPR render in emulation, block by block from voice start, at constant settings, a mid-voice speed and pitch change, and a ratio schedule that crosses 1.0, with failing alternatives and planted errors. |
| [verify/rig/](verify/rig/) | Wrappers around the published [tools/seq/verify](../seq/verify/) `PlayerRig` used by the two checks above: observation hooks, the tempo/BPM and reverse inputs, and the `.init_array` entry `0x1229c` (the FGPR constants) run before the rig is built. |

## Use the model

```python
import scratch_engine as SE
C = SE.load("/path/to/EP085_Main_R")
cents, ratio = SE.pitch_ratio(C, 0, 700)            # TIME STRETCH OFF, +7 semitones
out = SE.render(C, lambda j: x[j] if 0 <= j < len(x) else 0.0, ratio, 1000)
```

`render` returns one channel of float32 frames from the engine's output, before the envelope. Multiply by the
`Amplifier` gain from [tools/seq/voice_trigger.py](../seq/voice_trigger.py) (0.764541 at volume index 100 with no
envelope) to get the PlayerUnit's output. Not modelled here: reverse, pitch changes during a voice, loop wrap,
sample end, and the state the engine keeps from one voice to the next apart from the read fraction.

`scratch_engine.py` is the simpler, fresh-voice model and is kept as it was. It also does not flush denormals to
zero as the 1.60 NEON code does, so quiet or decaying signals (impulses, sine tails) can differ. For flush-to-zero,
reverse, RESMPL and voice sequences on one track, use `scratch_persistent.py` (next section).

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
```

Each prints `PASS` and exits 0, or prints `FAIL` and exits 1. The outputs below are from runs on 2026-12-16.

### check_scratch.py

`--quick` runs fewer cases, in a few seconds; the full run takes about a minute. A `--quick` run on 2026-12-16
printed:

```
ratio : 836 cases, 0 mismatches (4 outside the tables, not modelled)
render: 27 pitches, 39096 frames, 39096 bit-exact 
carry :   700 ->  1200 cents  carried fraction 0.991233  exact 1230/1236
carry :   700 ->   700 cents  carried fraction 0.991233  exact 1226/1236
carry :   700 ->     0 cents  carried fraction 0.929281  exact 1/1236
carry :   700 -> -1200 cents  carried fraction 0.991233  exact 1234/1236
carry :   333 ->  1200 cents  carried fraction 0.235367  exact 1234/1236
carry :   333 ->   700 cents  carried fraction 0.235367  exact 1236/1236
carry : 6 previous/next pairs, 6161 of 7416 frames bit-exact with this fresh-state model (A-F016)
carry : the rest is state this model does not keep: ratio-1 snap and carried gain (A-F018, A-H016)
PASS
```

A full run the same day printed (one `carry` line per pair omitted):

```
ratio : 7350 cases, 0 mismatches (15 outside the tables, not modelled)
render: 79 pitches, 296408 frames, 296408 bit-exact 
carry : 16 previous/next pairs, 13562 of 19776 frames bit-exact with this fresh-state model (A-F016)
carry : the rest is state this model does not keep: ratio-1 snap and carried gain (A-F018, A-H016)
PASS
```

The `carry` lines are a report, not a pass/fail test. The review checked whether the `carry` test really applies
the new pitch, because a setter call that keeps the same mode does nothing (A-F002). It does: the call made while
the previous voice still sounds is parked, and the new-voice path applies it at the trigger, so the new voice runs
at the new ratio from its first frame (A-F015). The frames that differ come from state this model starts fresh:
the ratio-1 snap (the `700 -> 0` row, where the carried fraction printed is also distorted by the snap) and the
carried gain `G` (A-F016, A-F018). The script exits 0 when the `ratio` and `render` checks pass.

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

**Rig stand-ins, for both checks** (from the `seq/verify` rig): a reader that serves float32 frames of a 44,100-frame
test signal, the PlaybackData and envelope settings objects, a tempo provider with a fixed value per block, a
zeroed task box, a bump allocator and thread stubs (single thread), 64 frames per block at 44.1 kHz.
