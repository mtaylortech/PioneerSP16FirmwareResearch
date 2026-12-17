# Subsystems findings ledger (firmware 1.60)

> **Editor's note (publication).** The evidence behind [docs/subsystems/](../../docs/subsystems/README.md), from one
> research session on 2026-12-16. IDs are **SS-F01–SS-F38** for findings (SS-F32–SS-F38 added in a second static pass the same day) and
> **SS-H01–SS-H14** for open questions
> (listed in [hypotheses.md](hypotheses.md)). The `SS-` prefix keeps them apart from the effects (`F`, `H`),
> sequencer (`S-F`, `S-H`), sample-player (`A-F`, `A-H`) and control-panel (`P-F`, `P-H`) IDs.
>
> Every address is for the 1.60 `EP085_Main_R` (12,000,396 bytes, SHA-256 `3d1392a6…5464`, image base `0x8000`) and
> is wrong for every other version. No firmware bytes, disassembly or decompiled listings are reproduced. Names of
> classes come from the binary's RTTI; names of functions are inferred.
>
> **Labels on every finding.**
> **S** = static: read from the binary, its strings and RTTI, or from the 1.60 root file system, with Ghidra 11.4.2
> decompiles and a capstone cross-reference index. Not run.
> **E** = emulated: the real 1.60 routine run under unicorn on synthetic inputs.
> **HW** = seen on one physical 1.60 unit, read-only, in the existing survey
> ([system-survey.md](../../docs/system-survey.md)). No new unit reads were made for this ledger.
> **P** = public documents (reviews, manuals), cited.
> **L** = inferred from the above.
>
> **Not reviewed by the worker/critic loop.** Unlike the effects, sequencer and sample-player ledgers, these findings
> had one independent read-through (no shared context) before publication, not a loop review with planted errors.
> That read-through re-checked about 30 claims against the binary; its corrections are folded in (SS-F08 input-unit
> wiring and the phase inverter, SS-F13 wording, SS-F21 opacity column, SS-F23 the 1000-entry message, SS-F26 inputs
> versus outputs).

## Audio input and output

**SS-F01 (S): the application hard-codes its five ALSA devices.** The modified JUCE
`ALSAAudioIODeviceType::scanForDevices` (`0x58b064`) does not enumerate cards. It registers fixed names:
- outputs `master` = `hw:ak4458audio,0`, `headphone` = `hw:ak4452audio,0`, `dsf_send` = `hw:ak4452audio,1`;
- inputs `input` = `hw:ak4452audio,0`, `dsf_return` = `hw:ak4452audio,1`.

"DSF" is the analog filter loop (the Dave Smith / Prophet-6 filter): send and return run on the second AK4452
interface. The running unit had exactly these five streams open (HW, survey).

**SS-F02 (S): one open call starts all five streams together.** `ALSAAudioIODevice::open` (`0x590320`):
- calls `snd_pcm_link` four times, so the five PCMs start and stop as one group, and `snd_pcm_prepare` on each;
- logs `gpioLevel = LOW` during the open;
- starts the `Juce ALSA` thread and two `ALSAInput` threads at JUCE priority 9 (the survey saw them at SCHED_FIFO
  99, HW);
- waits up to about 5 s (1000 polls of 5 ms) for the device to run, and otherwise reports `device didn't start`.

The 44,100 Hz, 64-frame period and 128-frame buffer of all five streams are HW (survey); the code passes the app's
setup unchanged (effects H016).

**SS-F03 (S): the audio thread waits on the three playback streams, then writes.** `ALSAThread::run` (`0x58e394`):
`snd_pcm_wait` (2000 ms timeout) on each playback PCM, `snd_pcm_avail_update`, the copy of the two capture buffers
into graph inputs 0–3 (SS-F05; the loop enters at `0x58e728` and does this before the callback at `0x58e4b0`), the
graph callback, the copy stage
(SS-F04), then the three writes. A write error logs `ALSA: write failure : <device>`, calls the system logger with
`ALSA error[%d]` and recovers with `snd_pcm_recover`. Each PCM has two buffers (stride `0x98`) and an index at
thread+`0x8bc`/`0x8c0`/`0x8c4`.

**SS-F04 (S): the copy from graph channels to the three output PCMs (answers effects H015).** ("Three DACs" in
H015 means three ALSA playback PCMs: the AK4458's one, and the two interfaces of the AK4452 driver. Whether
`ak4452audio,0` and `,1` are one chip or two is not settled here; two of the three PCMs also capture.) After the callback the thread
clears the per-PCM buffers (`0x5775c8`) and copies 2-channel slices from the callback buffer (thread+`0x208`) with
`AudioSampleBuffer::copyFrom` (`0x577d5c`). The argument tuples at the call sites give:

| Destination | Destination channels | Graph output channels |
|---|---|---|
| AK4458 (`master`) | 0, 1 | 6, 7 |
| AK4458 | 2, 3 | 4, 5 |
| AK4458 | 4, 5 | 2, 3 |
| AK4458 | 6, 7 | 0, 1 (the master pair) |
| AK4452 interface 0 (`headphone`) | 0, 1 | 8, 9 |
| AK4452 interface 1 (`dsf_send`) | 0, 1 | 10, 11 |

Graph channels 12 and 13 go to no DAC: they are the resample pair (effects F109–F114). The order of the AK4458 pairs
is reversed: the master pair is written to DAC slots 6 and 7. Which jack each slot reaches is not shown statically
(SS-H02).

**SS-F05 (S): the copy from the two ADC interfaces into the graph.** Graph inputs 0 and 1 come from the
`hw:ak4452audio,0` capture buffer (thread+`0x630`), inputs 2 and 3 from the `hw:ak4452audio,1` capture buffer
(thread+`0x760`, the analog filter return).

**SS-F06 (S): the master writer packs 8 channels of 32-bit samples as 16 "S16_LE" channels.** The modified
`ALSADevice::writeToOutputDevice` (`0x58df80`) has two paths:
- With its flag argument set (the master PCM only), each channel has a 0x38-byte converter record (device+`0x28`):
  +4 left shift, +8 integer clip, +0xc scale, +0x10 float clip, +0x18 double clip, +0x20 error-feedback flag,
  +0x28 double state, +0x30 last output.
  - Plain mode: y = round(x·scale), clipped to ±clip.
  - Error-feedback mode: v[n] = v[n−1] + x[n]·scale − y[n−1], clamped to ±clip, y[n] = round(v[n]); a first-order
    noise shaper.
  - Then y is shifted left, and the two 16-bit halves of each 32-bit word are swapped (high half first).
- The headphone and send PCMs use JUCE's ordinary conversion (flag 0).

This explains why the survey saw card 0 as **16 channels of S16_LE** (HW): eight 32-bit DAC words, written as
16-bit pairs. The scale, shift and whether error feedback is on are set at run time and were not found statically
(SS-H01).

**SS-F07 (S): the real-time system setup.** The start script `apl_start` sets `kernel.sched_rt_runtime_us=-1` (no
real-time throttling) and the `vm.dirty_writeback_centisecs` / `vm.dirty_expire_centisecs` to 500. Its helper
`irq_smp_affinity` puts the `sdma` (audio DMA) interrupts on CPU 1 and every other interrupt on CPU 0, leaving a
fixed list of interrupt numbers alone; `kswapd` is pinned to core 0. The survey saw all `sdma` interrupts on CPU 1
(HW).

**SS-F08 (S): what the device input unit does with the inputs (effects H059, H095).** `AudioDeviceInputUnit`
(ctor `0x1ade60`, 6 inputs and 8 outputs, object at sys+`0x3b4`; `processBlock` `0x1ad590`, vtable `0x8620e8`
slot 5). Its gain field +`0x84` is the constructor argument, config word 17 (2.0 in the product build, effects
H059; effects F111 gives the field as +`0x44`, but the constructor stores its argument at +`0x84`). Members:
+`0x88` `PhaseInverter`, +`0x8c` mute, +`0x90` level-meter source, +`0x94` peak detector, +`0x98`/`0x9c`/`0xa4`
mutes, +`0xa0` an output selector with three input pairs and one output pair. Inputs 0/1 are the `input` ADC,
2/3 the filter return, 4/5 the resample player (effects F109). Per block (the helper `0x576afc` is JUCE
`setDataToReferTo`, so the per-pair views alias the main buffer):
1. Channels 0/1 run through the phase inverter, a mute and the peak detector, in place.
   **No ×word-17 gain is applied to them.**
2. Channels 6/7 = channels 2/3 (the filter return, as received) × gain.
3. Channels 2/3 are muted in place by +`0x98`, and channels 4/5 by +`0x9c`; then both pairs are copied to private
   buffers (+`0x270`, +`0x308`).
4. The output selector picks one of {channels 2/3 after the mute, the same audio from the copy, channels 4/5 after
   their mute} into channels 2/3, which are then × gain.
5. Channels 4/5 = the copy of the muted 2/3, through a further mute (+`0xa4`), × gain.

The `PhaseInverter` (vtable `0x83df78`, slot 5 `0xe9a0c`) multiplies both channels by the constant −1.0 with no
condition, and the constructor always creates it. So, statically: **the line input is always phase-inverted**
(answers H095 statically) and the ×2 gain applies to the **filter return and resample paths** (channels 2–7), not to
the line input pair, which refines H059 as worded.

**SS-F09 (S): the multi-track unit's own input units are the record monitor and the auto-BPM detector (effects
H054).** The graph build (`0x1bc8d4`) creates a `RecMonitorUnit` (0x428 bytes, ctor `0x1ac134`, vtable `0x861c48`,
held at sys+`0x5d0`) and an `AutoBpmDetector` (0xa8 bytes, ctor `0x1a2c90`, vtable `0x8606e8`, held at sys+`0x618`),
and hands them to the `MultiTrackUnit` setters at `0x1be860` (`0x1c43f8`, stores +`0xf4`) and `0x1be86c`
(`0x1c4400`, stores +`0xf8`). So the MTU (`MultiTrackUnit`, the per-track mixer) input unit at +`0xf4` is the
input-monitor and cue mixer used by live sampling; that it runs on inputs 0–3 and writes outputs 14/15 comes from
effects H054's own wording (a guess there, not re-checked here) (`RecMonitorUnit::enableCue` / `disableCue` with an
`IMonitorMixer::MonitorSource` and `MonitorDestination`), and the one on inputs 0/1 is a tempo detector. What
`AutoBpmDetector` drives is SS-H07.

**SS-F10 (S): the graph and its worker threads.** The base graph (`0x1b6284`) holds the audio input and output
processor nodes, the MIDI input and output nodes, pre- and post-processing, `digitalResamplePlayerNode`,
`digitalResampleRecorderNode`, `deviceOutputUnitNode` and `deviceInputUnitNode`. The sampler graph (`0x1bc8d4`) adds
`multiTrackUnitNode`, `liveSamplingNode`, `compositeFxUnitNode`, `masterOutUnitNode`, `headphoneUnitNode`,
`masterAssignableSelectorNode`, `dsfDriveMasterNode` and `dsfDriveSendNode`. `HexaTrackAudioSystem` switches between a
sampler mode and a renderer mode (`switchToSamplerMode` / `switchToRendererMode`, 10,000 ms timeout); the worker
threads `AudioWorkerSC3`/`SC4` belong to the sampler mode and `AudioWorkerRC3`/`RC4` to the renderer mode (by name).
The survey saw only the SC pair running, at FIFO 99 on cores 2 and 3 (HW).

## Live sampling, resampling, slicing and import

**SS-F11 (S): live sampling classes and tasks.** `LiveSampling` (vtable `0x8465ec`), `RecorderController`,
`OnMemoryRecorder`, `LiveRecFileWriter`, `RecMonitorUnit` and `liveSamplingNode`. Asynchronous tasks:
`setLSMode`, `setRecLength(Fraction)`, `setLoopAfterRecMode`, `setNudgeSamplesInRing`, `startLiveRec`,
`stopLiveRec`, `unloadTrack`, `saveRecordedSample(track, SavedDeviceID)`. The model interface has get/set for the
sampling source, the recording threshold, the record length and the input-monitoring setting, and start/stop of the
recorder with an `IRecorder::STATE`. Record lengths: `1beat Hbeat Qbeat 2beat 4beat 8beat 16beat 32beat`
(L: one beat, a half and a quarter beat, then 2–32 beats).

**SS-F12 (S): a saved recording is a 44.1 kHz, 16-bit stereo WAV in `/LiveRec`.** The `createWriterFor` call in
`0x1369c0` (at `0x1371bc`) passes 44,100.0, 2 channels and 16 bits. File names are built from the prefixes `Smp`, `Lrc`,
`Saved` and `_Unknown` with `.wav`; a fixed `TEMP_RAS1.wav` name also exists. The target device IDs (`Int0`–`Int3`,
`Ext0`–`Ext3`) come from `TSP16VirtualPathSetting` (L: internal eMMC and USB).

**SS-F13 (S, L): a recording no longer than a 16th note is flagged.** At stop (`0x13bb70`, at `0x13bdf8`) the code
sets a flag when the take's length is at most (60.0 / tempo) · sample rate · 0.25 samples, with the run-time sample
rate (+`0x188`), and stores it in a 9-byte record at +`0x5d8`. That the flag means "discard" is L: its reader was
not traced. Tempo 99,999.0 is used as the "no tempo" sentinel.
The recorder keeps a 16 × 16 player array at +`0x194`.

**SS-F14 (S, building on emulated F109–F114): resampling records the device output pair 12/13.** The base graph
routes `deviceOutputUnitNode` channels 12 and 13 (the master mix at +0.5, effects F111) into
`digitalResampleRecorderNode`; SS-F04 shows these two channels reach no DAC.

**SS-F15 (S): live sampling has two refusal messages.** `Cannot open the LIVE SAMPLING Screen. Please turn off the
ARRANGEMENT in the ARRANGER screen.` and `CANNOT record SAMPLE BECAUSE MEMORY IS FULL`. The memory limit itself was
not found (SS-H10).

**SS-F16 (S): slice grids, manual and automatic.** `SliceGridHolder` (vtable `0x8a3068`) serves 16 scenes. Each
slice record holds the manual grid as a `juce::Array<int>` of sample positions (+`0x24`, count at +`0x2c`), `nGrids`
(+`0x30`), `windowOffset` (+`0x34`), the sample length (+`0x38`), a cached grid (+`0x3c`) and a mutex (+`0x4c`).
- `isManualSliced` is "manual count > 0".
- `resetGrids` clears the manual grid and sets `nGrids`, forced to 1 if the sample is shorter than
  `kMinLengthSamples` (the holder's +`0x14`, set at run time; its value is SS-H11).
- `setSliceGrids` copies a manual grid, and refuses one for a sample shorter than `kMinLengthSamples`.

This matches the project file, where `grids` is empty unless a slice was edited by hand
([project-format.md](../../docs/project-format.md)).

**SS-F17 (E): the automatic slice grid law.** `getSliceGridsInternal` (`0x32f8a0`) with no manual grid returns
`{0, length}` when length < `kMinLengthSamples`; otherwise n + 1 boundaries (n = `nGrids`) where boundary i is the
running sum of length / n in double precision, rounded to the nearest integer with ties to even (the routine adds
1.5·2⁵² and keeps the low word). With a manual grid it returns a copy of it. **Emulated:** the real routine, run under
unicorn with `malloc`/`realloc`/`free` stubbed, matched the Python law on 307 cases (lengths 6–2,822,400 samples,
n = 1–64, plus tie cases such as length 6 in 4 slices → 0, 2, 3, 4, 6), with no mismatch. Script:
[tools/subsystems/verify_slice_grid.py](../../tools/subsystems/verify_slice_grid.py).

**SS-F18 (S): the sample editor, by name only.** `SamplingEditManager` (`doOperation`, `didRecFinish`/`didRecCancel`,
editor load/save/close) and `AudioEditor` with three threads (`loadEditFileThread`, `saveEditFileThread`,
`closeEditFileThread`; the survey saw an `AudioEditor` thread, HW). It accepts `.wav`, `.aiff`, `.aif`. Saving
offers `SAVE SELECTION` and `SAVE&REPLACE`. The edit operations were not decompiled.

**SS-F19 (S): import, the UI side.** The browser filters samples with `*.wav;*.aif;*.aiff` ("Sample files"). The app
has its own `WavFormatDecoder` and `AiffFormatDecoder` (AIFF and AIFC; `FORM`/`COMM`/`SSND` chunks); JUCE's FLAC and
Ogg readers are linked but not offered by the filter (L). The static initialiser at `0x6b838` builds the app's general warning-message table, which
includes the import refusals:
`UNSUPPORTED FILE FORMAT`, `CANNOT LOAD SAMPLE BECAUSE MEMORY IS FULL`, `CANNOT LOAD SAMPLE OVER 64 SECONDS`,
`Maximum limit of players exceeded`, `FREE SPACE OF THE BUILT-IN MEMORY IS LESS THAN 10MB`, plus project and scene
"newer firmware" messages and a note on converting projects from firmware older than 1.40. Sample-rate converters
present: `dsp::SamplingFunctionSRC<Float2>` / `<Float4>` and `juce::ResamplingAudioSource`. Bit depths, rates and
the decode laws belong to the sample-player study (A-H014).

## UI layer

**SS-F20 (S): the UI is a JUCE 3.1.1 X11 client of `Xfbdev`.** The init script `fslgnome` runs `startx &`; the app
draws through JUCE's Linux peer (`LinuxComponentPeer::LinuxRepaintManager`). The frame buffer is 800 × 480 RGB565,
single-buffered (HW, [screen-capture.md](../../docs/screen-capture.md)). UI classes include `ViewControllerManager`,
`ViewDispatcher`, about fifty `*ViewController` classes, the `ParameterBox*` widgets, `infra::TiledImageCache`,
`ImageServer` and `UIThreadTimer`. The survey saw `UIThread` and `UIThreadTimer` at FIFO 99 on core 0 (HW).

**SS-F21 (S): screens are laid out from CSV skin files and drawn mostly from PNGs.** Counted in the extracted 1.60
root file system: the skin lives in `/root/gui/Resource/skin16`, with 91 layout files `layout/LS_L_xxx` (UTF-16
CSV; each row an element name, an opacity in percent (the header says 不透明度 [%]), then X, Y, width and height in a
1280 × 800 design space, not screen pixels), 1,907 PNGs in `picture/`, `LS_ColorList.csv` and `LS_TextList.csv`.
Parsed by `CsvSkinParser` and `SkinDataServer` into the `SkinLoadable*` widgets; missing data logs
`Skin data not found !`. That most visible text is drawn from the PNGs is L (from the small number of text
entries).

**SS-F22 (S): fonts.** From the extracted 1.60 root file system: one TrueType font, `/root/gui/pdj/fontdata/decker.ttf` (registered as `CustomFont`), plus
18-pixel BDF fonts per script in `/usr/share/fonts/bdf/` (`Pioneer_*_18.bdf`: ISO 8859, GB18030, BIG5-HKSCS,
KS X 1001, JIS X 0208). JUCE's font loader is patched to accept `ttf;bdf`. Liberation fonts are also installed.

## File browser, USB and MIDI

**SS-F23 (S): the file browser.** `BrowseViewController` with `BrowseFileFilter` (wildcard match), filter types
FOLDER and TEXT, ascending and descending sort, a preview with its own volume (`PREVIEW MONITOR`, `PREVIEW VOLUME`)
and a `sample preview` thread (seen running, HW). Top level: `Samples [INTERNAL]`, `Samples [USB]`, projects,
packages and scenes. Roots are `/mnt/emmc` and `/media/usb1/sda1`, with folders `Projects`, `Scenes`, `Samples`,
`RenderedAudio`, `System`, `LiveRec` and `System/.tmp` (layout in [storage.md](../../docs/storage.md)). A folder
with more than 1000 entries shows `The folder has over 1000 files/folders inside.` (1000 is put into the
message at `0x254b8c` and `0x25610c`; where the entry count is checked was not found). Several messages are built
from fragments at run time, so search the binary for the parts, not the whole sentence.

**SS-F24 (S, HW): the USB-B port is a gadget, MIDI by default.** `usb_gadget.sh` loads `g_midi2` by default and
swaps it for `g_mass_storage2` (exporting `/dev/mmcblk0`) in USB storage mode; the two are exclusive. The kernel log
shows `g_midi gadget: PIONEER DJ TSP-16 MIDI` on the `s1r72v27` device controller (an Epson part; HW, boot log).

**SS-F25 (HW, S): the USB-A host side has class-compliant USB audio/MIDI support built in.** The running kernel
configuration has `CONFIG_SND_USB_AUDIO=y`, and the boot log shows `snd-usb-audio` registered (HW). Whether the app
lets a USB MIDI keyboard on the host port play it is SS-H03.

**SS-F26 (S): every MIDI input is enabled, and every non-DIN MIDI output is classed as "USB".** `MidiManager`'s scan
(`0x1432c8`, vtable `0x847270` slot 10, i.e. `[vt+0x28]`; see SS-F33 for the interface it belongs to) makes two passes, both through JUCE's `iterateMidiDevices` (`0x58d49c`):
- `MidiInput::getDevices` (`0x594284`): it notes the input whose name contains `din` (the DIN MIDI IN) and enables
  **every** input with a callback through the audio device manager (`0x5944e8`, `0x5926a4`);
- `MidiOutput::getDevices` (`0x593c64`): it opens each output by index (`0x593cec`) and adds it (`0x148e74`) with an
  `isUSB` flag = the name does not contain `snd-din-midi`.

So any MIDI input the kernel offers is listened to, and any output other than the DIN port, the USB-B gadget or
(L) a device on the host port, is classed as USB. When the scan
runs (start-up only, or on hot-plug) is SS-H04.

**SS-F27 (S): MIDI THRU is a kernel switch.** The app writes `echo %d > /proc/midi_through` to the `midi_thru`
module; the DIN port is `/dev/din_midi` (`snd-din-midi`). USB stick events arrive through `UsbStorageManager`
(notify mount, unmount, remove, stop), `/proc/udev_usb1`, `/proc/udev_usbctn1` and `usb_unbind.sh`.

## Power, standby and undo

**SS-F28 (S): the power manager watches for activity and runs a standby timer.** `PowerManager` registers as an
observer of every button (IDs 0–0x24) and the volume controls; a volume move counts only after 4 steps of change.
Its thread (`0x562d04`, the survey's `PowerManager` thread, HW) waits up to 400 ms on an event each time round, checks 18 activity sources for
anything in the last 60,000 ms plus one further condition (`0x526770`), and on activity calls `0x69bf5c` with a global object, which
we read as restarting the standby timer (L, from the name of the setting and the log). The setting is `AUTO STANDBY`; the LED-frame producer (`0x55f888`) logs `transition Standby! `. There
is also an `IScreenSaverManager` and a `SCREEN SAVER` setting. The standby delay was not found (SS-H05).

**SS-F29 (S): five backlight levels.** `0x562be8` writes the brightness through `ioctl(/dev/backlight, 0x40047000)`:
levels 1–5 → 0x13, 0x2c, 0x5b, 0x9e, 0xf8; anything else → 10 (dim, L: the screen saver).

**SS-F30 (S): undo is one snapshot of the current pattern's steps.** `prj::UndoManager` (vtable `0x8b45a4`):
`setUndoablePoint` (`0x3796ac`) copies the `StepData` rows (152 bytes each, for every step) of every track of the
current scene and pattern into one buffer; `undo(bool)` (`0x379984`) pauses the sequencer (vt+`0x78` = 1, polling
vt+`0x7c`), copies the rows back, restores the saved length (`0x35428c`) and optionally notifies (vt+`0xc`);
`isUndoable` (`0x379180`) checks the snapshot is still for the same place. So there is **one level** of undo and it
covers the step sequence of one pattern; `Sequencer::setToIgnoreStepSequenceForUndo` exists. `juce::UndoManager`
is linked; its use is SS-H12.

## DJS-1000

**SS-F31 (P, S): the DJS-1000 is not in this binary.** The 1.60 `EP085_Main_R` has no `DJS` strings, and no DJS-1000
firmware was examined. Public sources on the DJS-1000 (bonedo.de test of firmware 1.03, 2017; DJ TechTools, 2017)
list differences that matter to a reimplementer: four outputs (one RCA master plus two 1/4" pairs) against the
SP-16's eight, a stereo input with output 2 usable as thru, two headphone outputs, no analog filter, a 7" touch
screen, a 2 × 8 pattern matrix, a piano roll, "Hot Slice", a performance FX knob, Pro DJ Link sync, WAV/AIFF 16- or
24-bit at 44.1 kHz, and the USB stick must stay in. The DJS-1000 reads SP-16 data from its firmware 1.4.

## Second static pass (2026-12-16, evening)

Static only, plus one Ghidra decompile per routine named; no unit access.

**SS-F32 (S, L): AUTO STANDBY is a 4-hour JUCE timer.** `PowerManager` is a `juce::Timer`. On activity its thread
(`0x562d04`, at `0x562ff0`–`0x563000`) calls `stopTimer` (`0x697918`) and then `startTimer` (`0x69bf5c`) with
**14,400,000 ms = 4 hours**; about 13 sites in `PowerManager` do the same, among them every UI-observer handler
(buttons, pads, ribbon, rotaries, touch: `0x5630c4`, `0x5630ec`, `0x563114`, `0x56313c`, `0x563164`, `0x56318c`,
`0x5631b4`), unconditionally. Only the volume handler (`0x564254`) checks machine setting 5 first (setting lookup
`0x14b4ec(id, default)`, a binary search over 0x8c-byte setting records) and stops the timer if it is zero; so what
setting 5 is, and how AUTO STANDBY OFF disables standby, is not settled (L). When the timer
fires, `0x5663fc` (L: `timerCallback`) stops it, checks `0x566378` and, if that allows it, calls a method
(`vt+0xc`) on each object in its listener list (L: the `IStandbyReqReceiver`s; a `ProjectManager::goStandbyMode`
task exists). `0x566378` allows standby at once if the object at +`0x10c` is null; otherwise it refuses if any
of three objects returns non-zero from a query (L: "busy"), and also when machine setting 7 equals 0x31 (`'1'`); what those three objects and setting 7 are is not traced. Answers the delay half
of SS-H05; what standby turns off is still open.

**SS-F33 (S): the MIDI device scan is `IMidiDeviceManager`'s first method.** `MidiManager`'s RTTI lists five bases:
`MidiSender` (offset 0), `IMidiDeviceManager` (0x8c), `IMidiSysMsgSender` (0x90), `IMidiChModeMsgSender` (0x94) and
`ISequencerTransport::Listener` (0x98). The secondary vtable for `IMidiDeviceManager` (header at `0x8472c4`,
offset-to-top −0x8c) has as its first method after the destructors a thunk (`0x1432c0`: `this −= 0x8c`) to the scan
`0x1432c8`. No direct caller of the scan or the thunk exists; it is also slot 10 of `MidiManager`'s
primary vtable, so it is only reached by a virtual call (primary slot 10, or `IMidiDeviceManager` slot 2). A sweep for `[vt+8]` calls on a pointer at +0x8c found only unrelated async-task code. When the
scan runs is still SS-H04.

**SS-F34 (S, L): in reachable code, `juce::UndoManager` exists only inside JUCE's `TextEditor`.** Its vtable
(`0xaae018`) is referenced only by its constructor `0x68b854` and destructor `0x68a018`. The constructor has two
callers: `juce::TextEditor`'s constructor (`0x7d0e84`), and `0x82ada4`, which builds one with (0x7fffffff, 10000),
JUCE `CodeDocument`'s arguments (L), and which nothing calls or references. `0x7c3b0c` is `TextEditor`'s destructor.
`TextEditor`s are built by the app's `SkinLoadableTextEditor` (`0x38efcc`), by `juce::Label`'s editor (reachable
from `SkinLoadableLabel`), by two factory test pages and by JUCE code. So the app's own undo is `prj::UndoManager`
alone (SS-F30). Whether a user can ever trigger the text-field undo on the unit is L (it has no keyboard shortcut path
known here). Answers SS-H12.

**SS-F35 (S, L): project limits from `prj::Config` (256 sample slots).** The default constructor `0x359284` fills
`prj::Config` with 16, 16, 16, 1, 999, 64, 1, 1, 2, 8 (words 0–9), the imported-sample folder name `[Imported]` and
the extensions `.tpkg`, `.scn` and `.prj`. `ProjectArchiver`'s constructor (`0x3304b4`) asserts
`0<config.nMaxSamples()` and allocates (`word0 × word1` + 1) × 4 bytes (a null-terminated table). Both `ProjectArchiver` constructions
(calls at `0x342958` and `0x343030`) pass a freshly built default `Config`, and the assertion names the product
`nMaxSamples()`, so **nMaxSamples = 16 × 16 = 256** (S; that this is the user-visible sample limit is L). The
meaning of the other words is L (999 and 64 fit a pattern or arrangement count and a step count, not checked).
This gives the slot count behind `Maximum limit of players exceeded` only as L; the byte budget behind the two
"memory is full" messages is still SS-H10.

**SS-F36 (S): the widget layer by numbers.** Of the 1,665 classes with RTTI names: 605 are `juce::`; 52 end in `ViewController`
(screens, L), 65 in `WidgetController` (11 of them popup controllers), 46 start with `ParameterBox` (parameter cells), 59 end in
`View`, and 11 are `SkinLoadable*` widgets (`Button`, `CustomButton`, `Drawing`, `FileTreeComponent`,
`ImageComponent`, `Label`, `MultiImage`, `TextEditor`, `View`, `View::ISkinAppliable`, `Widget`). The
`SkinLoadable*` set is the whole bridge from the CSV skin (SS-F21) to JUCE components (L). The full list is
[symbols/classes-rtti-1.60.csv](../../symbols/classes-rtti-1.60.csv).

**SS-F37 (S, L): a static config holds 2,822,400 frames, the 64-second limit (L).** The literal pools at `0xbdea8`
and `0xbeae8` each hold the pair 16,934,400 / 2,822,400, loaded as one 8-byte block (`vldr d16` at `0xbde64` and
`0xbe974`) into +8/+0xc of a function-local static object whose vtable is `BufferedAudioSource::Config` (`0x832d80`),
in the `AudioSourceHelper` code. 2,822,400 is 64 s at 44.1 kHz, so this is very likely the import length limit
behind `CANNOT LOAD SAMPLE OVER 64 SECONDS` (L); 16,934,400 is six times that, 384 s (L: a total budget, not
checked). `prj::Config` word 5 is also 64 (SS-F35) and may be the source of the same number. Where the check is made
is still SS-H10. (An earlier draft of this ledger said no such constant existed: the search missed it because it sits
in the second word of an 8-byte literal.)

**SS-F38 (S): `kMinLengthSamples` is 8,192 samples.** The `SliceGridHolder` constructor is `0x32f85c` (it loads the
vtable as `0x8a3060` + 8, which is why a search for `0x8a3068` missed it). It stores its third argument at +`0x14`,
the field `getSliceGridsInternal` compares against (SS-F16), and 16 at +`0x18`. Its only caller (at `0x1bb674`)
passes **0x2000 = 8,192**. So a sample shorter than 8,192 samples (about 0.19 s at 44.1 kHz) gets a single slice
`{0, length}` and refuses a manual grid. Answers SS-H11.
