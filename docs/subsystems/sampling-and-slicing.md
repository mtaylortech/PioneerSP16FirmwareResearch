# Live sampling, resampling, slicing, the sample editor and import (1.60)

How the 1.60 app records new samples, cuts them into slices, edits them and loads them from storage. Labels and IDs
as in the [README](README.md); the evidence is in the
[findings ledger](../../research-notes/SS-subsystems/findings-ledger.md). Everything here is **static** except the
slice-grid law, which was run in emulation. Sample decoding itself (bit depths, sample rates, the read path) belongs
to the [sample-player study](../sample-player/README.md) (A-H014).

## Live sampling (SS-F11–SS-F13, SS-F15)

Classes (S): `LiveSampling`, `RecorderController`, `OnMemoryRecorder` (records into memory), `LiveRecFileWriter`
(writes the take), `RecMonitorUnit` (input monitoring and cue) and the graph's `liveSamplingNode`.

What the user can set, from the model interface and the task names (S):
- the sampling source and a recording threshold (L: a level that starts the take);
- the record length: 1 beat, ½ beat, ¼ beat, 2, 4, 8, 16 or 32 beats (`1beat Hbeat Qbeat 2beat …`, L for the
  reading of H and Q);
- loop-after-record mode, a nudge in the ring buffer, and input monitoring.

Rules found (S):
- At stop, a take no longer than one 16th note at the current tempo, (60 / BPM) × sample rate × 0.25 samples, is
  flagged (S). That the flag means the take is thrown away is L: the code that reads it was not traced.
- A saved take is a **WAV, 44.1 kHz, 16-bit, stereo**, written to a `LiveRec` folder on the chosen device, with a name
  built from `Smp`, `Lrc` or `Saved` (and `_Unknown`).
- The LIVE SAMPLING screen will not open while the arrangement is on (`Please turn off the ARRANGEMENT in the
  ARRANGER screen.`), and recording stops with `CANNOT record SAMPLE BECAUSE MEMORY IS FULL`. How much memory it may
  use is SS-H10.
- A project has room for **256 sample slots**: the project archiver sizes its table from `prj::Config` as
  16 × 16 and calls it `nMaxSamples` (SS-F35, S; that this is the user-visible limit is L). The memory budget in bytes was not found.

## Resampling (SS-F14)

Resampling records the device output pair 12/13: the master mix at +0.5 gain from the output stage (effects
F109–F114, emulated). The graph routes it to `digitalResampleRecorderNode`, and the ALSA copy stage
([audio-io.md](audio-io.md#the-copy-stage-ss-f04-ss-f05-answers-effects-h015)) sends these two channels to no DAC
(S).

## The input monitor (SS-F09)

What you hear from the input while sampling comes from the `RecMonitorUnit` inside the multi-track unit, on graph
inputs 0–3, writing outputs 14/15 (S). Its source and destination are chosen with `enableCue` / `disableCue`. See
[audio-io.md](audio-io.md#the-input-path) for what happens to the input before it gets there.

## Slicing

### Manual and automatic grids (SS-F16, S)

Each sample slot's slice data holds a manual grid (sample positions), `nGrids`, `windowOffset` and the sample length
([project-format.md](../project-format.md) has the file side). A sample counts as **manually sliced** when its manual
grid is not empty. Resetting clears the manual grid and sets `nGrids` (1 if the sample is shorter than a minimum
length, `kMinLengthSamples` = **8,192 samples**, about 0.19 s at 44.1 kHz; SS-F38, S). A manual grid is refused for a sample below that minimum.

### The automatic grid law (SS-F17, E)

With no manual grid, a sample of `length` samples in `n` slices gets n + 1 boundaries:

```
if length < kMinLengthSamples:  grid = [0, length]
else:  acc = 0.0 (double);  repeat n + 1 times:  append round_half_even(acc);  acc += length / n
```

The running sum (not i·length/n) and ties-to-even rounding are the routine's own. Example: 44,101 samples in 16
slices → 0, 2756, 5513, 8269, 11025, …, 41345, 44101. **Emulated:** the real `0x32f8a0` matched this law on 307
cases with no mismatch; run [tools/subsystems/verify_slice_grid.py](../../tools/subsystems/verify_slice_grid.py) with
your own 1.60 binary.

UI classes for slicing (S): `SetSliceViewController`, `GridSlicePopupWidgetController`, `SliceModePadController` and
the `ParameterSlice*` widgets.

## Sample editor

From SS-F18.

`SamplingEditManager` runs edit operations (`doOperation`) and hears when a recording finishes or is cancelled.
`AudioEditor` loads, saves and closes the file being edited on three separate threads, and takes `.wav`, `.aiff` and
`.aif`. Saving offers `SAVE SELECTION` and `SAVE&REPLACE` (S). The edit operations themselves were not decompiled.

## Import, the UI side (SS-F19)

- The browser offers `*.wav;*.aif;*.aiff` as "Sample files" (S). The app has its own WAV and AIFF/AIFC decoders;
  JUCE's FLAC and Ogg readers are linked but not offered (L).
- Refusals, by message (S): `UNSUPPORTED FILE FORMAT`, `CANNOT LOAD SAMPLE BECAUSE MEMORY IS FULL`,
  `CANNOT LOAD SAMPLE OVER 64 SECONDS` (a static `BufferedAudioSource::Config` holds 2,822,400 frames = 64 s at
  44.1 kHz, very likely this limit; where it is checked was not found, SS-F37),
  `Maximum limit of players exceeded`, and
  `FREE SPACE OF THE BUILT-IN MEMORY IS LESS THAN 10MB`.
- Several of these messages are assembled from fragments at run time (for example `CANNOT LOAD SAMPLE` +
  `OVER 64 SECONDS`), so search the binary for the parts. They sit in the app's general warning-message table.
- Two sample-rate converter families are linked (`dsp::SamplingFunctionSRC`, `juce::ResamplingAudioSource`). Which
  one converts an imported file that is not 44.1 kHz is SS-H09, shared with A-H014.
