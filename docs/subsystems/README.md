# Subsystems of the 1.60 app outside the DSP

The parts of the TORAIZ SP-16 application that the effects, sequencer, sample-player and control-panel studies did
not cover: how audio gets in and out of the codecs, live sampling and resampling, slicing and the sample editor,
import, the screen and its skin, the file browser, USB and MIDI devices, power and standby, undo, and how the
DJS-1000 differs. It is a first map. Most results are **static only**, and each page says which.

**Scope: firmware 1.60 only.** Every address is a virtual address in the 1.60 `EP085_Main_R` (12,000,396 bytes,
SHA-256 `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`), wrong for every
other version. No firmware bytes, disassembly, decompiled listings or skin assets are reproduced. Read
[DISCLAIMER.md](../../DISCLAIMER.md) first.

## How to read these pages

- **Labels.** Every claim carries one:
  - **S** = static: read from the binary, its strings and RTTI, or the 1.60 root file system. Not run.
  - **E** = emulated: the real 1.60 routine run under unicorn.
  - **HW** = seen on one physical 1.60 unit, read-only, in the existing [system survey](../system-survey.md).
  - **P** = public documents, cited.
  - **L** = inferred.
- **IDs.** Findings are `SS-F01`–`SS-F38` in
  [research-notes/SS-subsystems/findings-ledger.md](../../research-notes/SS-subsystems/findings-ledger.md); open
  questions are `SS-H01`–`SS-H14` in [hypotheses.md](../../research-notes/SS-subsystems/hypotheses.md).
- **Review.** These results had one independent read-through before publication. They were **not** reviewed by the
  worker/critic loop that reviewed the effects, sequencer and sample-player results, and no new reads were made on a
  unit for them.

## Status

| Topic | Page | What is established | Evidence |
|---|---|---|---|
| ALSA devices, the copy to the three DACs (effects H015) | [audio-io.md](audio-io.md) | The five fixed devices, linked start, the full graph-to-DAC and ADC-to-graph channel maps, the master writer's 32-bit packing and noise-shaping option | S; stream geometry HW |
| Input path and THRU (effects H054, H059, H095) | [audio-io.md](audio-io.md#the-input-path) | What the device input unit does per channel pair; the line input is always phase-inverted; the multi-track unit's own input units are the record monitor and an auto-BPM detector | S |
| Real-time setup and threads | [audio-io.md](audio-io.md#real-time-setup) | RT throttling off, interrupt placement, sampler and renderer worker pairs | S; threads HW |
| Live sampling and resampling | [sampling-and-slicing.md](sampling-and-slicing.md) | Classes and tasks, record lengths, the 16th-note minimum, the saved WAV format, the resample source | S |
| Slicing | [sampling-and-slicing.md](sampling-and-slicing.md#slicing) | The automatic grid law; how manual grids are stored and checked; the 8,192-sample minimum | **E** (bit-exact) for the automatic law; S for manual grids |
| Sample editor and import (UI side) | [sampling-and-slicing.md](sampling-and-slicing.md#sample-editor) | Formats offered, refusals and limits by message | S |
| Screen, skin, fonts | [ui-layer.md](ui-layer.md) | JUCE X11 on `Xfbdev`, CSV layouts and PNGs, the fonts | S; screen HW |
| File browser, USB, MIDI devices | [browser-usb-midi.md](browser-usb-midi.md) | Browser roots and limits; USB-B gadget modes; USB host MIDI support; how MIDI inputs are classed | S; kernel HW |
| Power, standby, backlight, undo | [power-and-undo.md](power-and-undo.md) | Activity watch and the 4-hour standby timer, backlight levels, one-level pattern undo (JUCE's undo only in text fields) | S |
| DJS-1000 | [djs-1000.md](djs-1000.md) | Public feature differences; not in this binary | P |

## What is still open

The open questions with their next tests are in
[hypotheses.md](../../research-notes/SS-subsystems/hypotheses.md). The ones that matter most to a reimplementer:

- **SS-H01:** the master DAC converter's scale, shift and noise-shaping setting.
- **SS-H02:** which jack each DAC slot pair reaches (needs a recording on a unit).
- **SS-H03, SS-H04:** whether a USB MIDI keyboard on the host port works, and when MIDI devices are rescanned.
- **SS-H05:** what standby turns off (the 4-hour delay is found).
- **SS-H10:** the sample memory budget and where the 64-second import limit is checked.
- **SS-H07:** what the auto-BPM detector drives.

## Tools

[tools/subsystems/verify_slice_grid.py](../../tools/subsystems/verify_slice_grid.py) runs the 1.60 automatic
slice-grid routine from your own binary in emulation and checks the published law.
