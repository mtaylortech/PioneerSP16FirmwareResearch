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
| [volume.py](volume.py) | The volume input of the Amplifier (A-H010): "velocity" is the volume index `PU+0x19c`; lock 4 replaces it for one trigger on trigger types with bit 2 (or bit 0 with retrigger mode); clamp(volume + LFO term, 0, 127) latched at the Amplifier trigger. Reuses envelope.py's volume law and stages. This is VELOCITY (CC 26); track VOLUME (CC 7) is the mixer fader in volume_cc.py. |
| [verify/check_volume.py](verify/check_volume.py) | Static instruction assertions plus 78 emulated cases (volume indices −1000…1000, LFO values, a lock grid, deferred-trigger gate cases, 6 held-out) against the real PlayerUnit, PPM and Amplifier; four alternative laws must fail; `--plant a\|b\|c\|d` must exit 1. |
| [glide.py](glide.py) | Glide on a sample track (A-H011): there is none in 1.60. "Glide" (CC 5 / CC 65) exists only in the MIDI-CC name lists for MIDI-track CC output and as the MULTI MODE FILTER effect parameter; MIDI-in CC 5 has no handler, CC 65 goes to an effect parameter. A trigger's pitch reaches the Scratch engine at once (voice start via PU+0x170 -> 0x1648d4, or live on a type-8 pitch lock); the rate push always uses flag 1, so the engine's 512-frame rate smoother 0xde63c never engages in mode 0. `Player(c, glide=None)` drives scratch_engine.Track through these paths; `GLIDES` holds the rejected alternatives. |
| [verify/check_glide.py](verify/check_glide.py) | Static assertions recomputed from your app (glide strings not referenced by PlayerUnit/TimeStretch code, with a positive control; MIDI-in CC table: no CC 5, CC 65 -> effect slot; flag-1 push), the 0x1648d4 law (-2600..+2600 cents), and fixed + random held-out trigger sequences in emulation: no 0xde63c ramp, no CC-table reads (read-hook control on the SEMI table), output unchanged with the CC entries at 0xff, glide.Player bit-exact (L and R). A forced flag-0 state is the positive control. `--plant ratio512\|cents_linear\|ratio_linear\|one_pole\|per_block\|late_block\|start_prev` must FAIL. |
| [lfo.py](lfo.py) | The track LFO (A-F065–A-F074): `LfoProcessor` per block (speed, sync, depth, phase, type, Trigger / Free / Sample & Hold, retrigger, lifecycle receivers, setWaveform) on the shared oscillator re-stated from [tools/fx/osc.py](../fx/osc.py) (uses [tools/fx/crmath.py](../fx/crmath.py) for correctly rounded sin/cos), plus the destination laws (PlayerUnit pitch and volume, mixer fader / pan / knob, effects, MIDI). Constants and tables (SEMI/CENT, the oscillator random table, the SYNC fractions built by `.init_array`) are read from your file. |
| [verify/check_lfo.py](verify/check_lfo.py) | Runs lfo.py against the real 1.60 `LfoProcessor`, PPM listener and PlayerUnit in emulation: static assertions, the value per block over the setting grid and events, lifecycle sequences, non-player destinations, alternative laws that must fail and `processMono` direct; `--plant waveidx\|speed1\|noretrig\|depthsign\|bypass\|wf_keep\|…` must exit 1. Uses the rigs in [verify/rig/](verify/rig/) (`lfo_rig.py`, `lfo_rig2.py`). One run takes about 3 GB of memory. |
| [choke.py](choke.py) | Choke groups (A-F075–A-F078): the resolver (lowest triggering track of a group wins, the others are stopped) and the 44-sample Amplifier close from block frame 0, on top of envelope.py. |
| [verify/check_choke.py](verify/check_choke.py) | Runs choke.py against the real resolver, setter, stop and three PlayerUnit/PPM pairs in emulation: static assertions, 39 cases plus 24 held-out (frozen seeds), 3,000 random resolver configurations; `--plant a\|b\|c` (close 43, different groups choke, group −1 chokes) must exit 1. |
| [sample_decode.py](sample_decode.py) | Sample decoding on the player's load path (A-F079–A-F083): which files load (extension, container, PCM 16/24-bit, 1–2 channels, 44,100 Hz only), the status codes for refusals, the conversion x = int × 2^−(n−1) (mono copied to both channels) and the 64.0 s / pool limits. Constants are read from your file with their instruction words asserted. |
| [verify/check_decode.py](verify/check_decode.py) | Builds WAV/AIFF/AIFC test files at run time and loads them through the real 1.60 loader and read path in emulation: static assertions, 28 load-gate cases, 96 conversion cases (all eight converters, float32 bits), alternative laws that must fail, the frame limit and pool exhaustion; `--plant scale\|endian\|interleave\|mono_zero\|rate` must exit 1. |
| [volume_cc.py](volume_cc.py) | MIDI CC 7 (VOLUME) vs CC 26 (VELOCITY) (A-H018): CC scaling lo + ((hi-1-lo)·v)/127 (both ranges {0,128}, so v), VOLUME = fader table 0x83e050[v] (f32 ×128, closed form included) through a 100-sample linear GainSmoother, VELOCITY = AmpEnvelopeData +0x40 → Amplifier law 0x3492f8 latched per trigger (voice part in volume.py). |
| [verify/check_volume_cc.py](verify/check_volume_cc.py) | Static assertions on the MIDI-in CC path; emulation of the real CC 7 / CC 26 handlers, TrackUnit::processBlock with the real PlayerUnit; all 128 values of both laws bit-exact; the owner's unit dB numbers (text constants) within tolerance and the swapped tables failing; a running-voice case bit-exact vs the model; `--plant a\|b\|c` must exit 1. |
| [scene_xfade.py](scene_xfade.py) | Scene change on a sample track's voice (A-H017). Not a crossfade: the Amplifier's 44-sample CLOSE from the scene offset (the retrigger/choke primitive), then at offset + 44 the track is swapped to the new scene's sample, stretch settings, Amplifier curves and envelope-bypass flag; the voice is off until the next trigger (which then starts at the swap point if it is pending in that block). Includes the lifecycle quirks (stale counters, stop end cancelling a pending swap, stale HALF retrigger H038) and the Amplifier's 132-sample enveloped/dry mixer. `run(scenes, sched, nblk)`. Extends choke.py / envelope.py. |
| [verify/check_scene_xfade.py](verify/check_scene_xfade.py) | Static assertions on the scene path (PPM listener 0x15a510 -> 0x165ef8 -> render / voice / Amplifier stage) with negative scans; emulation through the real PPM listener: C2 grid, lifecycle sequences and two held-out random sets, raw float32 bits L/R and written flags vs the model; 14 alternative laws must fail (incl. an instantaneous change); `--plant a\|b\|c\|d` must exit 1. |
| [track_chain.py](track_chain.py) | The track chain after the voice (A-F094–A-F098): the TrackUnit's scene listener (volume, pan, send with the scene offset), the 100-sample ramps, pan law, 128-sample mute fade, fader and send, on top of scene_xfade.py; the track part re-states [tools/fx/track_mix.py](../fx/track_mix.py). |
| [verify/check_track_chain.py](verify/check_track_chain.py) | Runs track_chain.py against the real PlayerUnit inside the real TrackUnit block with the real scene switcher: static assertions (stage order, listener path), a grid of scene changes over offsets, pan, fader, send and signals, held-out sets, mute lifecycle and alternative laws; `--plant a\|b\|c` (constant-power pan, 127-sample mute fade, switch one frame early) must exit 1. Reuses check_scene_xfade.py's rig. |
| [double_step0.py](double_step0.py) | The double step 0 at a pattern-switch wrap (A-F099–A-F100): two FULL steps, the copy at o + 44, the stale close step for o ≥ 21; also the general retrigger hand-over used by note_pitch.py and voice_alloc.py. |
| [verify/check_double_step0.py](verify/check_double_step0.py) | Real PlayerUnit and PPM with FULL at (b, o) and (b + 1, 0) over offsets, shapes, pitches and velocities, plus frozen held-out cases; `--plant lead12\|close45\|step` must exit 1. |
| [note_pitch.py](note_pitch.py) | MIDI note → voice pitch per stretch mode (A-F201–A-F204): which notes trigger which tracks, the cents law and the clamp or fold; constants read from your file. |
| [verify/check_note_pitch.py](verify/check_note_pitch.py) | All 128 notes × several track pitches × the three stretch modes through the real MIDI handlers and pitch setter, and the hand-over from pad, MIDI and sequenced sources; `--plant ref60\|clamp2500\|close45` must exit 1. |
| [voice_alloc.py](voice_alloc.py) | Voice allocation (A-F205–A-F209): one voice per track, the last FULL in a block wins, and the rule for a trigger that lands during a running close. |
| [verify/check_voice_alloc.py](verify/check_voice_alloc.py) | Static assertions (16 tracks, one PlayerUnit each, no global cap with a planted positive), 2–4 real tracks in one emulator against their solo renders, and triggers during a close incl. frozen held-out; `--plant close43\|close45\|start43\|offset44\|boundary` must exit 1. |
| [verify/multitrack_rig.py](verify/multitrack_rig.py) | Several real PlayerUnits (own PPM, manager, Amplifier, reader stand-in) on one emulator, with per-track stand-in names (used by check_voice_alloc.py). |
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
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_decode.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_volume_cc.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_scene_xfade.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_track_chain.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_double_step0.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_note_pitch.py
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_voice_alloc.py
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

### check_decode.py

About 5 seconds on 2026-12-17 (the per-case pool lines omitted):

```
== S static (constants from your app; converter selection literals in both analyze functions)
PASS S1: all 8 converters are literals of WavFormatDecoder::analyze and AiffFormatDecoder::analyze (+0xbc120 raw copy in Aiff)
PASS S2: Config rate 44100 (0xbf230), max frames 2822400 / max bytes 16934400 (0xbdea8), page 0x1000 x 0x10000 (0x56e824)
== A load gate: real loader 0xc021c status + source fields vs model.analyze
   wav float (fmt 3, 32 bit)              real 1 model 1 
   wav extensible 0xfffe                  real 1 model 1 
   wav 8-bit                              real 1 model 1 
   wav 32-bit pcm                         real 1 model 1 
   wav 3 channels                         real 1 model 1 
   wav 48000                              real 1 model 1 
   wav 22050                              real 1 model 1 
   wav 96000                              real 1 model 1 
   wav 44099                              real 1 model 1 
   wav byteRate 0                         real 6 model 6 
   wav no data chunk                      real 1 model 1 
   wav extra LIST chunk + fmt size 18     real 0 model 0 
   upper-case .WAV                        real 0 model 0 
   upper-case .AIF                        real 0 model 0 
   .aiff AIFF                             real 0 model 0 
   aiff 48000                             real 1 model 1 
   aiff 22050                             real 1 model 1 
   aiff COMM size 20                      real 1 model 1 
   aifc fl32                              real 1 model 1 
   aifc ulaw                              real 1 model 1 
   aiff 8-bit                             real 1 model 1 
   wav content named .flac                real 1 model 1 
   wav content named .mp3                 real 1 model 1 
   wav content named .aif                 real 1 model 1 
   aiff content named .wav                real 1 model 1 
   no extension                           real 1 model 1 
   empty path                             real 2 model 2 
   wav short data (header says more)      real 5 model 5 
PASS A: 28 gate cases (formats, rates, extensions, malformed headers): real status == model, 0 mismatching
== B conversion: real read 0xbfa28 -> 0xbfbe8 -> converter vs model.read (float32 bits)
   WAV        16-bit 1 ch  converter 0xbc194  (4 signals done)
   WAV        16-bit 2 ch  converter 0xbc370  (4 signals done)
   WAV        24-bit 1 ch  converter 0xbc22c  (4 signals done)
   WAV        24-bit 2 ch  converter 0xbc518  (4 signals done)
   AIFF       16-bit 1 ch  converter 0xbc13c  (4 signals done)
   AIFF       16-bit 2 ch  converter 0xbc290  (4 signals done)
   AIFF       24-bit 1 ch  converter 0xbc1cc  (4 signals done)
   AIFF       24-bit 2 ch  converter 0xbc428  (4 signals done)
   AIFC-NONE  16-bit 1 ch  converter 0xbc13c  (4 signals done)
   AIFC-NONE  16-bit 2 ch  converter 0xbc290  (4 signals done)
   AIFC-NONE  24-bit 1 ch  converter 0xbc1cc  (4 signals done)
   AIFC-NONE  24-bit 2 ch  converter 0xbc428  (4 signals done)
   AIFC-twos  16-bit 1 ch  converter 0xbc13c  (4 signals done)
   AIFC-twos  16-bit 2 ch  converter 0xbc290  (4 signals done)
   AIFC-twos  24-bit 1 ch  converter 0xbc1cc  (4 signals done)
   AIFC-twos  24-bit 2 ch  converter 0xbc428  (4 signals done)
   AIFC-in24  16-bit 1 ch  converter 0xbc13c  (4 signals done)
   AIFC-in24  16-bit 2 ch  converter 0xbc290  (4 signals done)
   AIFC-in24  24-bit 1 ch  converter 0xbc1cc  (4 signals done)
   AIFC-in24  24-bit 2 ch  converter 0xbc428  (4 signals done)
   AIFC-sowt  16-bit 1 ch  converter 0xbc194  (4 signals done)
   AIFC-sowt  16-bit 2 ch  converter 0xbc370  (4 signals done)
   AIFC-sowt  24-bit 1 ch  converter 0xbc22c  (4 signals done)
   AIFC-sowt  24-bit 2 ch  converter 0xbc518  (4 signals done)
PASS B: 96 format x signal cases, 5376 reads + whole-sample reads, all 8 converters exercised: 0 mismatching
== C alternative laws (each must FAIL against the real converters)
   alt scale         equal to real in 0 / 8 format cases
   alt endian        equal to real in 0 / 8 format cases
   alt interleave    equal to real in 4 / 8 format cases
   alt mono_zero     equal to real in 4 / 8 format cases
   alt int32_shift8  equal to real in 8 / 8 format cases
PASS C: scale 1/(2^(n-1)-1), swapped endianness, swapped channels, mono->zero right each fail on >= 1 case
   note: int32<<(32-n) * 2^-31 is the same number as int * 2^-(n-1) (exact in float32): indistinguishable (equal in all cases)
== D limits: max frames boundary (16-bit mono) and pool exhaustion
   frames 2822400: real status 0 (frames 2822400, pages 1379), model 0
   frames 2822401: real status 9 (frames 2822401, pages 0), model 9
PASS D1: 2822400 frames load (status 0), 2822401 frames are refused (status 9), model agrees
PASS D2: pool exhaustion -> status 3, model agrees (4 loads)
RESULT: PASS (0 failing checks)
```

With `--plant scale` section B reports 72 mismatching cases and it exits 1.

### check_volume_cc.py

About 2 seconds on 2026-12-17 (23 `ok` lines omitted). The `owner` figures are the unit measurements:

```
== S static (51 instruction assertions, 11 vtable slots)
== E emulation
    VOLUME  10 vs 50:  -27.959 dB (owner -27.97)
    VOLUME  25 vs 50:  -12.041 dB (owner -12.04)
    VOLUME  75 vs 50:   +7.044 dB (owner +7.04)
    VOLUME 100 vs 50:  +12.041 dB (owner +12.04)
    VOLUME 127 vs 50:  +18.062 dB (owner +18.02)
    VOLUME   1 vs 100:  -54.000 dB (owner -54.00, +-1)
    VOLUME   2 vs 100:  -50.000 dB (owner -50.00, +-1)
    VOLUME   3 vs 100:  -48.000 dB (owner -48.00, +-1)
    VOLUME   5 vs 100:  -45.000 dB (owner -45.00, +-1)
    VELOCITY  10 vs 127:  -35.830 dB (owner -35.85)
    VELOCITY  25 vs 127:  -19.134 dB (owner -19.13)
    VELOCITY  50 vs 127:   -9.669 dB (owner -9.67)
    VELOCITY  75 vs 127:   -5.248 dB (owner -5.25)
    VELOCITY 100 vs 127:   -2.332 dB (owner -2.33)
    gain on the voice, CC 7 100 -> 50 before block 2 (sample 128): s127 1.000000, s128 1.000000, s129 0.992500, s178 0.625000, s227 0.257501, s228 0.250000, s229 0.250000
  (1 s)
RESULT: PASS (0 failures)
```

With `--plant a` (VOLUME through the velocity law) the unit comparison fails (for example VOL 25: −9.465 vs
−12.04) and it exits 1.

### check_scene_xfade.py

About 10 seconds on 2026-12-17 (25 `ok` lines omitted):

```
== S static
held-out H1 (v1, post hoc): seed 20261218, 30 cases, case-list sha256 291ae9fa18a7464e1040a388583628422e74de8c4cfc0fe3c0ebfd6e1d46687e
held-out H2 (v2): seed 20261219, 40 cases, case-list sha256 3417ff50937a5aa5b026e3be745dd2ba08e624df443874e030d1e3a6ed619de5
== E (46 cases)
== H1 (30 cases)
== H2 (40 cases)
== ALT alternative laws (each must fail >= 1 case)
RESULT: PASS (0 failures)
```

With `--plant a` the held-out set H2 reports 0/40 cases bit-exact and it exits 1.

### check_track_chain.py

About 31 seconds on 2026-12-17:

```
== S static
  ok    S: 68 instruction assertions (processBlock order, write-back, mute update, switchSync, listener defaults, TrackUnit listener 0x1cc1c0, writer 0x1c8634, member ctor args)
  ok    S: F095 stage order in 0x1ca58c: PlayerUnit(+0xcc) -> OutputSelector(+0x10c) -> OutputSelector(+0x118) -> Mute#2(+0x130) -> OutputSelector(+0x114) -> Pan(+0x128) -> Mute#1(+0x12c) -> VolumeKnob(+0x138) -> VolumeFader(+0x134) []
  ok    S: fader table 0x83e050 = track_chain.volume_table() (128/128 bit-equal)
  ok    S: TrackUnit (RTTI) has base IScenePatternSwitchListener at +0x98; its vtable 0x864ef4 slot 2 = 0x1cc1b8
    IScenePatternSwitchListener implementors (18): AssignableUnit, CompositeFxUnit, DaveSmithManager, FxParameterManagerBase, HeadphoneRouter, InsertFxParameterManager, LfoProcessor, LiveSampling, MasterFxParameterManager, MidiTrackParamManager, N3prj11UndoManagerE, Output12Router, PlayerParameterManager, SectionSequencer, SendFxParameterManager, Sequencer, TrackUnit, VolumeProxy
    rig: member vptrs ['0x83d540', '0x83d570', '0x83e380', '0x83e3c0', '0x83e4a0', '0x83e4e0', '0x83d1d8']; VolumeFader index 100, VolumeKnob index 0, Mute#1 +0x84 0 (real ctors)
    rig: parameter struct clamps vol (0, 127) pan (-64, 64)
  ok    rig: real parameter-struct clamp fields +0x1c/+0x20 = model VOL_RANGE (0, 127) / PAN_RANGE (-64, 64)
held-out: seed 20261220, 30 cases, case-list sha256 e645bd2c74b3f37584144026a8c5d45e5f4304847db8104d62c56b6e51482fcc
== C2 grid (290 cases)
  ok    C2 grid: 290/290 cases bit-exact (ch0..ch5 raw float32, 779520 samples)
== C3 mute (7 cases)
    C3_mute_hold: 0 samples differ in blocks 2..9 (the mute fade-out at block 2 and fade-in at block 6 only)
  ok    C3 mute: 7/7 cases bit-exact (ch0..ch5 raw float32, 23040 samples)
== held-out (30 cases)
  ok    held-out: 30/30 cases bit-exact (ch0..ch5 raw float32, 92928 samples)
    real entry counts: {'0x1ca3c8': 2332, '0x1cc1c0': 336, '0x1c8634': 336, '0x15a510': 336}
  ok    the real TrackUnit listener 0x1cc1c0, writer 0x1c8634, PPM listener 0x15a510 and mute update 0x1ca3c8 ran
  ok    listener order [TrackUnit, PPM] gives the same output as [PPM, TrackUnit] (C2_sin_o40_p37_f127_s100)
  ok    C3(b): PlayerUnit state (0x1f0 bytes) identical every block, muted blocks 2..5 vs no mute (10 blocks)
  ok    C3(b): blocks 8..9 (after the 128-sample fade-in) identical to the unmuted run
  ok    C3: the mute is audible in blocks 2..7 (control)
  ok    C3(c): alternative 'mute pauses the player' fails (1024 samples)
== ALT alternative laws (each must fail >= 1 case)
  ok    alternative no_scene_params (original A-H019 claim) fails 319/327 cases
  ok    alternative ramp_from_swap_point                   fails 321/327 cases
  ok    alternative ramp_at_block_start                    fails 217/327 cases
  ok    alternative fade_in_128_after_swap                 fails 298/327 cases
  ok    alternative dip_100_at_swap                        fails 322/327 cases
  ok    alternative constant_power_pan                     fails 325/327 cases
  ok    alternative mute_fade_127                          fails 325/327 cases
  ok    alternative switch_one_frame_early (close 43)      fails 325/327 cases
RESULT: PASS (0 failures)
```

With `--plant a` (constant-power pan) it exits 1.

### check_double_step0.py

About 293 seconds on 2026-12-17:

```
== S static (54 instructions, 4 jump-table words)
  ok    S: latch -> close -> start frame -> Amplifier path assertions, 0 mismatches
  ok    S: stores to Amplifier +0xc8 (close step) = ['0xc844c', '0xc85a0', '0xc913c', '0xc9290', '0xc92b0', '0xc9594', '0xc967c', '0xc97cc']; none in the state-4 case c90c4..c90f8 (control c913c found)
  ok    S: stores to Amplifier +0x130 (CLOSE) only in the two ctors: ['0xc84c4', '0xc8610']
  ok    S: PlayerUnit stores to +0x154/+0x18c = the known set (18 sites, control 0x167e28 = c9c10 result)
  ok    rig: Amplifier +0x130 after prepareToPlay = 44 (model CLOSE 44)
== E development grid
  case list sha256 c9abe5ae2fbcba16
  ok    E: development grid, 522/522 runs (D, R2, R1) bit-exact on every L/R float32 word
  ok    E: voice starts at 0x166dc4 = (b, o+44) for o <= 19 and (b+1, 44) for all o (0 deviations)
== H held-out (frozen): 24 cases, list sha256 37a136a5574b8590
  ok    H: held-out, 72/72 runs bit-exact
== ALT alternative laws (development grid, D/R2/R1)
  ok    ALT A3_step_recomputed fails: 90/522 runs differ
  ok    ALT count_not_restarted fails: 90/522 runs differ
  ok    ALT close43 fails: 522/522 runs differ
  ok    ALT close45 fails: 522/522 runs differ
  ok    ALT copy_12_early fails: 522/522 runs differ
PASS (0 failures, 293 s)
```

With `--plant close45` (a 45-sample close) it exits 1.

### check_note_pitch.py

About 22 seconds on 2026-12-17:

```
== S static
  ok    S: 42 instructions + 4 vtable words as stated
  constants decoded from the app: {'lo': 24, 'hi': 72, 'ref': 48, 'scale': 100, 'm2_lo': 35, 'm2_hi': 60, 'm2_neg': -12, 'm2_pos': 12, 'ch1_max': 15, 'clamp': 2400, 'fold': 1200}
== N note -> trigger / pitch (development grid)
  ok    N dev: every note-on (notes 0..127, 6 track pitches, modes 0/1/2) -> trigger tuples, StepData type 15 / lock 0 / lock 4 and the setter's +0xc0/+0xc8 equal note_pitch: 2268 triggers, 0 mismatching messages
  ok    N dev full chain (dispatcher -> PPM -> PU render, mode 0): 98/98 voice pitches equal
== N held-out (other pitches, track 0 and track 5 on channel index 6)
  ok    N held-out: 2028 triggers, 0 mismatching messages
  ok    N held-out full chain: 98/98 voice pitches equal
== ALT
  ok    ALT A4 S-F059 rule in every mode differs from the emulated law on 270/588 (mode, P, note) cases
  ok    ALT A5 offset as ratio after clamp differs from the emulated law on 120/588 (mode, P, note) cases
== H hand-over through L / PAD / MIDI (held-out offsets, pitches, seed 99)
  ok    H: 162/162 retrigger runs bit-exact vs double_step0.run (every L/R float32 word)
  ok    H: voice start (4, o+44) and first changed frame (4, o) in every run (0 deviations)
PASS (0 failures, 22 s)
```

With `--plant ref60` (reference note 60) it exits 1.

### check_voice_alloc.py

About 93 seconds on 2026-12-17:

```
== S static (33 instruction assertions)
  ok    S: build loop / constructTrack / ctor / reader / MultiTrackUnit loop assertions, 0 mismatches
  ok    S: HexaTrackAudioSystem vtable word 0x863e7c (slot 55) = graph build 0x1bc8d4
  ok    S: direct callers of 0x162f10 = ['0x1bb56c'] (expected ['0x1bb56c'])
  ok    S: direct callers of 0xdeb68 = ['0x1630ac'] (expected ['0x1630ac'])
  ok    S: direct callers of 0xc84e8 = ['0x1630c0'] (expected ['0x1630c0'])
  ok    S: direct callers of 0x1bacec = ['0x1bc808'] (expected ['0x1bc808'])
  ok    S: direct callers of 0x15bea0 = ['0x1bb5a0'] (expected ['0x1bb5a0'])
  ok    S: PlayerUnit vtable 0x84a788 literals only at 0x16320c (ctor, control) and 0x161118 (dtor 0x161054); ctor addresses never taken as data
  ok    S: constructTrack 0x1bacec: 1 return(s); none reachable avoiding the PlayerUnit ctor call 0x1bb56c (control 0x1bae14 avoidable: 1); the call is not in a loop: True
  ok    S: callee walk (depth 5, 224 functions) from trigger/render roots reaches the choke resolver 0x1c3d38 (control) and no PlayerUnit/PPM/manager/Amplifier/reader constructor ([])
== E1 four real PlayerUnits on one emulator
  ok    E1: each track with all four sounding == the same track alone, raw float32: 24/24
  ok    E1: == voice_alloc.run_tracks: 24/24
  ok    E1: heap allocations during trigger + render: [0]
== E2 FULL during a close: 60 schedules x 6 configs + 6 held-out (list 4452e7ad0fdae1d3)
  ok    E2: rig Amplifier +0x130 = 44 (model CLOSE 44)
  ok    E2 development: raw float32 vs voice_alloc.run 360/360
  ok    E2 development: voice starts at 0x166dc4 == voice_alloc.voice_starts 360/360
  ok    E2 held-out: raw float32 vs voice_alloc.run 6/6
  ok    E2 held-out: voice starts at 0x166dc4 == voice_alloc.voice_starts 6/6
  ok    ALT restart_gain1 fails: 246/360 runs differ
  ok    ALT start_o_plus44 fails: 222/360 runs differ
  ok    ALT step_recomputed fails: 240/360 runs differ
  ok    ALT count_not_restarted fails: 246/360 runs differ
PASS (0 failures, 92 s)
```

With `--plant boundary` (the closing boundary moved) it exits 1.

**Rig stand-ins, for all checks** (from the `seq/verify` rig): a reader that serves float32 frames of a 44,100-frame
test signal, the PlaybackData and envelope settings objects, a tempo provider with a fixed value per block, a
zeroed task box, a bump allocator and thread stubs (single thread), 64 frames per block at 44.1 kHz.
