# tools/player: sample-player models (firmware 1.60)

Models of the 1.60 sample player, documented in [docs/sample-player/](../../docs/sample-player/README.md). MIT,
like the rest of `tools/`. No firmware bytes: every constant is read at run time from **your own** 1.60
`EP085_Main_R` (SHA-256 `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`); the loader refuses any
other file.

| File | What |
|---|---|
| [scratch_engine.py](scratch_engine.py) | The TIME STRETCH OFF engine (`TimeStretchScratch`): `load(app)`, `pitch_ratio(c, mode, cents)`, `render(c, x, ratio, nframes, f0=0.0)`. Needs `numpy`. Bit-exact for a fresh voice at a constant pitch, forward play (A-F007). `f0` is the read fraction carried over from the track's previous voice (A-F015). |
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

## Run the check

The check uses the emulation rig in [tools/seq/verify](../seq/verify/) and needs the same inputs (your app file
and the target libraries, see [tools/seq/README.md](../seq/README.md)) and the same packages
(`tools/seq/verify/requirements.txt`, plus `numpy`). From the repository root:

```
SP16_APP=/path/to/EP085_Main_R SP16_LIBDIR=/path/to/lib python3 tools/player/verify/check_scratch.py --quick
```

`--quick` runs fewer cases; the full run takes several times longer. A full run on 2026-12-16 printed (one
`carry` line per pair omitted):

```
ratio : 7350 cases, 0 mismatches (15 outside the tables, not modelled)
render: 77 pitches, 288904 frames, 288904 bit-exact
carry : 16 previous/next pairs, 13562 of 19776 frames bit-exact (open, A-F016)
PASS
```

The `carry` lines are a report, not a pass/fail test: the model starts the engine's filters fresh, so some frames
of a following voice differ (A-F015, A-F016). The script exits 0 when the `ratio` and `render` checks pass.
