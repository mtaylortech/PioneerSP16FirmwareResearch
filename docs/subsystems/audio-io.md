# Audio in and out: ALSA, the three DACs and the input path (1.60)

How the 1.60 app moves audio between its graph and the codecs: one AK4458 eight-channel DAC and two stereo AK4452
interfaces. Labels and IDs as in the [README](README.md); the evidence is in the
[findings ledger](../../research-notes/SS-subsystems/findings-ledger.md). This page answers effects **H015**
statically and advances **H054**, **H059** and **H095**.

## The five devices (SS-F01, SS-F02)

The app's modified JUCE ALSA layer does not search for sound cards. It opens five fixed PCMs (S):

| JUCE device | ALSA PCM | Direction | Use |
|---|---|---|---|
| `master` | `hw:ak4458audio,0` | playback | the eight main outputs |
| `headphone` | `hw:ak4452audio,0` | playback | headphones |
| `input` | `hw:ak4452audio,0` | capture | the line input |
| `dsf_send` | `hw:ak4452audio,1` | playback | send to the analog filter |
| `dsf_return` | `hw:ak4452audio,1` | capture | return from the analog filter |

All five are linked with `snd_pcm_link`, so they start and stop together. The open call logs `gpioLevel = LOW`,
starts the audio thread and two input threads, and gives up with `device didn't start` after about 5 s (S). On the
surveyed unit all five ran at 44,100 Hz with 64-frame periods and 128-frame buffers (HW,
[system-survey.md](../system-survey.md#audio-devices)).

## One period, step by step (SS-F03)

The `Juce ALSA` thread, on core 1 at FIFO 99 (HW), runs a loop in `ALSAThread::run` (`0x58e394`) (S):

1. waits on each of the three playback PCMs (`snd_pcm_wait`, 2 s timeout) and checks `snd_pcm_avail_update`;
2. copies the two capture buffers (filled by the two `ALSAInput` threads) into graph inputs 0–3 (below);
3. runs the audio graph for 64 frames;
4. clears the three output buffers and copies graph outputs into them (below);
5. writes the three PCMs. On a write error it logs `ALSA: write failure : <device>`, sends `ALSA error[n]` to the
   system log and calls `snd_pcm_recover`.

## The copy stage (SS-F04, SS-F05; answers effects H015)

"The three DACs" means the three playback PCMs: the AK4458's, and the two interfaces of the AK4452 driver (whether
those are one chip or two is not settled here). Two of the three also capture.

Graph outputs to devices (S):

| Graph output channels | Device | Device channels |
|---|---|---|
| 0, 1 (master pair) | AK4458 | 6, 7 |
| 2, 3 | AK4458 | 4, 5 |
| 4, 5 | AK4458 | 2, 3 |
| 6, 7 | AK4458 | 0, 1 |
| 8, 9 | AK4452 interface 0 (headphones) | 0, 1 |
| 10, 11 | AK4452 interface 1 (filter send) | 0, 1 |
| 12, 13 | none: the resample pair (effects F109–F114) | – |

The AK4458 pairs are written in reverse order. Which rear jack each DAC slot drives is not known (SS-H02).

Devices to graph inputs (S): `hw:ak4452audio,0` capture → inputs 0, 1; `hw:ak4452audio,1` capture (the filter
return) → inputs 2, 3.

## The master writer: 8 × 32-bit as 16 × S16 (SS-F06)

The survey saw the AK4458 PCM as **16 channels of S16_LE** (HW). The writer explains it (S): for the master PCM only,
each float sample is converted to a 32-bit integer, either by rounding (`round(x·scale)`, clipped) or with
first-order error feedback (`v[n] = v[n−1] + x[n]·scale − y[n−1]`, clamped, `y[n] = round(v[n])`, a simple noise
shaper), shifted left, and then its two 16-bit halves are swapped so the high half comes first. Eight such words fill
one 16-slot S16 frame. The headphone and filter-send PCMs use JUCE's ordinary conversion. The scale, shift and
whether error feedback is on are run-time values not yet found (SS-H01).

## The input path

### Device input unit (SS-F08; effects H059, H095)

The "graph" is the app's JUCE audio processor graph: the network of processing units (input, tracks, effects,
outputs) that runs once per 64-frame period. `AudioDeviceInputUnit` (`0x1ade60`, `processBlock` `0x1ad590`) is its
first unit. It takes six inputs, the line input (0/1), the analog filter return (2/3) and the resample player (4/5,
effects F109), and produces eight channels. Per block (S):

| Output channels | Made from |
|---|---|
| 0, 1 | the line input, through a `PhaseInverter`, a mute and a peak detector, **without** the ×gain |
| 2, 3 | an output selector's choice of: the filter return after a mute, the same audio from a copy, or the resample player after its own mute; then × gain |
| 4, 5 | a copy of the muted filter return, through a further mute, × gain |
| 6, 7 | the filter return as received, × gain |

The gain is config word 17, 2.0 in the product build (effects H059). Read statically, the ×2 belongs to the analog
filter return and resample paths, not to the line input, which refines H059 as worded. The `PhaseInverter`
multiplies both line-input channels by −1.0 with no condition and is always created, so **the line input is always
phase-inverted** (answers effects H095 statically; SS-H08 records the emulator test that would upgrade it).

### The multi-track unit's input units (SS-F09; effects H054)

H054 asked what the `MultiTrackUnit`'s (the per-track mixer's) two own-input units at +`0xf4` and +`0xf8` are. The
graph build hands it (S):
- +`0xf4`: a **`RecMonitorUnit`**, the input monitor and cue mixer of live sampling (`enableCue` / `disableCue`
  with a monitor source and destination). H054's wording has it running on inputs 0–3 and writing outputs 14/15;
  that part was a guess there and is not re-checked here.
- +`0xf8`: an **`AutoBpmDetector`** on inputs 0/1. What its result drives is SS-H07.

## Real-time setup

From SS-F07 and SS-F10.

- `apl_start` turns off real-time throttling (`kernel.sched_rt_runtime_us=-1`) and sets the dirty-page writeback
  and expiry to 5 s (S).
- `irq_smp_affinity` puts the audio DMA (`sdma`) interrupts on CPU 1 with the audio thread and every other interrupt
  on CPU 0 (S; seen on the unit, HW).
- The graph has a sampler mode and a renderer mode. `AudioWorkerSC3`/`SC4` (seen running on cores 2 and 3, HW) are
  the sampler-mode workers; `AudioWorkerRC3`/`RC4` belong to the renderer mode (by name, S; SS-H13).
- The graph's nodes: input and output processors, MIDI in and out, pre- and post-processing, the resample player and
  recorder, the device input and output units, then the multi-track unit, live sampling, the composite FX unit, the
  master and headphone units, the master assignable selector and the two analog-filter drives (S).
