# tools/player: sample-player models (firmware 1.60)

Models of the 1.60 sample player, documented in [docs/sample-player/](../../docs/sample-player/README.md). MIT,
like the rest of `tools/`. No firmware bytes: every constant is read at run time from **your own** 1.60
`EP085_Main_R` (SHA-256 `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`); the loader refuses any
other file.

| File | What |
|---|---|
| [scratch_engine.py](scratch_engine.py) | The TIME STRETCH OFF engine (`TimeStretchScratch`): `load(app)`, `pitch_ratio(c, mode, cents)`, `render(c, x, ratio, nframes, f0=0.0)`. Needs `numpy`. Bit-exact for a fresh voice at a constant pitch, forward play, on the white-noise check (A-F007). It does not yet flush denormals to zero as the 1.60 NEON code does, so quiet or decaying signals (impulses, sine tails) can differ; see below. `f0` is the read fraction carried over from the track's previous voice (A-F015). |
| [verify/check_scratch.py](verify/check_scratch.py) | Runs the model against the real 1.60 routines in emulation: the stretch setter's pitch and speed laws (`ratio`), the engine output (`render`) and the carried fraction between voices (`carry`). |

## Use the model

```python
import scratch_engine as SE
C = SE.load("/path/to/EP085_Main_R")
cents, ratio = SE.pitch_ratio(C, 0, 700)            # TIME STRETCH OFF, +7 semitones
out = SE.render(C, lambda j: x[j] if 0 <= j < len(x) else 0.0, ratio, 1000)
```

`render` returns one channel of float32 frames from the engine's output, before the envelope. Multiply by the
`Amplifier` gain from [tools/seq/voice_trigger.py](../seq/voice_trigger.py) (0.764541 at volume index 100 with no
envelope) to get the PlayerUnit's output. Not modelled: reverse, pitch changes during a voice, loop wrap, sample
end, and the state the engine keeps from one voice to the next apart from the read fraction (A-H016).

**Known gaps found by the review (2026-12-16).** The worker/critic loop confirmed the engine's laws (A-F005–A-F008)
and found two things this file does not do yet:

- **Flush-to-zero.** The 1.60 engine runs on NEON, which flushes denormal floats to zero in the half-band grid, the
  cubic, the gain and the tone sections. The reviewed model, which flushes, is bit-exact on impulses, sines and
  noise; without flushing, only the noise check is covered. The flush constant here (`c.flush`) also differs from
  the one at `.bss 0xb82468`, but that code path is unreachable (the section state is clamped to ±2), so it has no
  effect on output.
- **The persistent engine (A-F018).** Between voices the engine keeps its fraction, gain `G`, last ratio and section
  states, and at ratio 1 a carried fraction decays by 15/16 per frame (the ratio-1 snap). A model with that state
  is bit-exact on constant-pitch voice sequences in the review; it is not published here yet (A-H016).

## Run the check

The check uses the emulation rig in [tools/seq/verify](../seq/verify/) and needs the same inputs (your app file
and the target libraries, see [tools/seq/README.md](../seq/README.md)) and the same packages
(`tools/seq/verify/requirements.txt`, plus `numpy`). From the repository root:

```
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_scratch.py --quick
```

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
