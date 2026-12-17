# What shapes the SP-16's sound

> **Read [DISCLAIMER.md](../DISCLAIMER.md) first.** This page is an analysis that draws on the rest of this
> repository, on the SP-16 service manual, and on public statements by the people who built the instrument. It adds
> no new measurements. **Scope: firmware 1.60.**

How much of the TORAIZ SP-16's tone comes from its software, which parts of the code push the sound in a particular
direction, and which parts come from the hardware. Claims carry the finding IDs used elsewhere in the repo: effects
IDs (`F0xx`, `H0xx`) are in the [effects ledger](../research-notes/F-effects/findings-ledger.md), sample-player IDs
(`A-F0xx`, `A-H0xx`) are in the [sample-player ledger](../research-notes/AE-sample-player/findings-ledger.md), and
subsystems IDs (`SS-F0x`, `SS-H0x`) are in the [subsystems ledger](../research-notes/SS-subsystems/findings-ledger.md). Labels follow the rest of the repo:
**confirmed**, **likely** or **guess**. A statement with no label is confirmed in the code or in emulation, not on a
unit. Claims citing `SS-` findings are **static** readings of the code. Statements marked *inference* are this
page's own reasoning from the findings.

## Summary

- **The digital engine is close to transparent.** It is 32-bit float throughout, with unity-gain bus sums and
  100-sample linear ramps on the fader, pan, send and drive gains. There is no fixed, always-on EQ, exciter,
  saturator or limiter on the CPU path
  (F095–F114; [signal-flow.md](effects/signal-flow.md)). With TIME STRETCH OFF, pitch 0, the effects off and the
  filter open, the software passes a sample through essentially unchanged.
- **Most of the instrument's character comes from hardware:** the Dave Smith Instruments analog filters, the AKM
  converters and the analog output stages.
- **No hidden "special sauce" was found in the code.** The one place where the code clearly colours the sound is
  the **pitch engine**. Pitching down darkens a sample and lowers its level by a fixed law. Pitching up aliases.
- **The main design choice is the hybrid architecture:** a clean digital front end feeding real analog filters.
  The low-pass filter's cutoff and resonance knobs are analog controls; the microcontroller does not read them.

## How much the software contributes

The answer depends on how the instrument is used (*inference* from the findings cited):

| Use | Main source of tone | Why |
|---|---|---|
| Sample at pitch 0, TIME STRETCH OFF, effects off, filter open | Hardware | The engine is near-transparent at ratio 1 and the mix is at unity gain |
| Pitched down, TIME STRETCH OFF | **Software** | The resampler adds low-pass sections and a level drop (A-F005–A-F008) |
| Pitched up, TIME STRETCH OFF | **Software** | No anti-alias filter: at octave ratios the engine just drops samples (A-F005–A-F008) |
| M.TMP | Software | A time-domain splice stretcher plus a linear resampler (A-F022–A-F031) |
| RESMPL | Software | The same resampler as OFF, varispeeded to the tempo (A-F020, A-F021) |
| Analog filter on | Hardware | The code only routes the signal and sets the DRIVE gain |
| Insert, Master or Send effects | Software | Pioneer's own effect designs ([effects/](effects/README.md)) |
| Hot mixes, DRIVE turned up | Both | The code never clips internally; clipping happens in the converter or the analog stage |

## Where the code shapes the sound

### 1. Pitching down: darker and quieter

The OFF-mode engine (`TimeStretchScratch`, the default for one-shot drums) is not a neutral resampler (A-F005–A-F008;
[sample-player/README.md](sample-player/README.md)).

- It interpolates on a 2× half-band grid (a 23-tap FIR) with a 4-point cubic, which is better than linear
  interpolation. On a unit, the model nulled to −42.5 dB at +7 semitones, against −33.7 dB for linear
  interpolation (A-F014, *likely*; one unit, one sample).
- **Below a ratio of 1 (pitching down) it adds first-order recursive low-pass sections and applies a gain law.** At
  −12 semitones the level drops to about 0.867 (about −1.2 dB) and the top end rolls off. More than an octave down,
  a third section is added. On a unit, the −12 take needed no gain correction against this model, while the
  alternatives needed about 0.86 (A-F014, *likely*).
- Result (*inference*): pitched-down samples come out rounder, darker and slightly quieter by design.

### 2. Pitching up: aliasing

- Above a ratio of 1, the only filtering is the half-band grid. At exactly +12 and +24 semitones the engine is
  plain decimation (A-F005–A-F008).
- Example, in emulation: a 15 kHz sine played at +12 semitones comes out as a 14,104 Hz alias, only 0.88 dB down
  (A-F007).
- Result (*inference*): pitched-up material sounds brighter and grittier, closer to an older hardware sampler than
  to a clean modern resampler.

### 3. Small differences between hits

- The resampler's fractional read position, gain and filter state carry over from one voice to the next on the
  same track (A-F015, A-F016, A-F018). So two hits on the same pad can start at different sub-sample phases,
  depending on what the track played before. At octave ratios this changes which samples are kept, so brightness
  can vary slightly from hit to hit. That this is a side effect rather than a design intent is a *guess*.

### 4. Master tempo (M.TMP)

- Despite the name, the FGPR engine is not a frequency-domain stretcher. It is a time-domain splice engine: it jumps
  to a correlation-searched position every 640 or 1,280 samples and crossfades, with a **linear** resampler for
  pitch (A-F022–A-F031). Splice artefacts on sustained material, and less top-end accuracy than OFF mode, are to be
  expected (*inference*). It has not yet been compared with recordings from a unit (A-H015).

### 5. Gain staging and headroom

- Tracks are summed at gain 1.0 with **no headroom scaling** (F098). Pan is a linear balance with **0 dB at the
  centre**, so there is no −3 dB dip in the middle (F097). Faders go up to +6 dB (F096).
- Every DAC channel gets a fixed gain of **−0.5**: −6 dB plus a polarity flip (F111). If the converter maps
  1.0 to full scale, that leaves 6 dB above full scale in the float mix before it clips (*inference*; the scale is
  open, SS-H01). That an inverting analog stage undoes the flip is a *guess* (F111).
- There is no limiter or soft clipper anywhere on the CPU path (F106, F109). An overdriven mix is therefore **hard
  clipped by the float-to-integer converter** (SS-F06, static), not saturated musically.
- The master converter either rounds or applies **first-order error feedback**, a simple noise shaper. Which one is
  active, and at what scale, is still open (SS-F06, SS-H01). That setting determines the exact clip point and the
  shape of the noise floor.

### 6. DRIVE is digital gain into the analog filter

- The panel microcontroller reads the DRIVE knob (the service manual lists it as `AD_DRIVE`), and the gain is applied
  in software: 1 + 3·(i/1023)², from 0 to +12.04 dB, before the DAC that feeds the analog filter (F107). DRIVE
  therefore sends a hotter signal into the filter's input. At the top of its range, with loud material, the converter
  may hard-clip first (*inference*). Which of the two is heard at high DRIVE has not been measured.

### 7. Brief dips when settings change

These are short dips at the moment something changes, not a steady change in tone.

- 2-band EQ: a one-time dip to a gain of 0.51–0.82 (about −5.8 to −1.7 dB), lasting 1.5–3.6 ms, the first time a
  slot is switched on (F228, H030; measured on a unit, *likely*).
- The Insert compressor starts 147 samples late after it is activated (F148; in emulation, audibility a *guess*).
- Changing the analog filter's routing fades the signal down over 128 samples and back up over 128 samples,
  with no crossfade (F187). Output selectors do the same (F209, F212).

### 8. Resampling and live sampling

- Resampling records the master mix at **+0.5 gain (−6 dB)** (F109, SS-F14). Live-sampled takes are saved as
  **44.1 kHz, 16-bit, stereo** WAV files (SS-F12, static). How resampled takes are saved has not been traced. If they
  use the same writer, each bounce inside the instrument loses a little level and resolution (*inference*).
- The code always inverts the line input's polarity (SS-F08, static). That this matches an inverting analog front end is a
  *guess*.

## Where most of the sound comes from: hardware

From the SP-16 service manual (the device list in section 6.2, the control table, the pin assignment list and
the test-mode pages) and public sources:

- **Analog filters.** Dave Smith Instruments designed two discrete voltage-controlled filters, derived from the
  Prophet-6, and the SP-16 has a stereo pair of them: a 4-pole resonant low-pass and a 2-pole high-pass
  ([Sequential](https://sequential.com/2016/04/dsi-pioneer-dj-collaborate/)). According to
  [CDM](https://cdm.link/2016/04/we-talked-to-dave-smith-about-those-pioneer-sampler-filters/), the low-pass
  resonance is limited so the filter cannot self-oscillate, and the high-pass resonance is fixed.
- **The low-pass cutoff and resonance are analog controls.** The manual's control table lists them as not
  controlled by a microcomputer, so they sweep continuously with no stepping. The high-pass cutoff is set through
  the panel microcontroller and a DAC7811 multiplying DAC.
- **Filter routing.** On the master, the main-output DAC *likely* feeds the filter through a hardware selector:
  the manual names a GPIO signal `SEL_x THRU/DSF`, but the master route has not been traced (F191). On a track, the
  signal leaves through its own DAC (AK4452), passes through the filter and returns through an ADC (AK5386), and the
  code applies ×2 gain on the return (SS-F08, static). The digital side adds no
  block delay to this loop (F189). The analog round-trip latency is unknown (F191).
- **Converters.** All AKM: an AK4458 8-channel DAC for outputs 1–8, AK4452 DACs for the headphones and the filter
  send, and AK5386 ADCs for the input and the filter return. The master clock is 22.5792 MHz, in the 44.1 kHz
  family, so no sample-rate conversion is needed ([subsystems/audio-io.md](subsystems/audio-io.md)).
- **Analog stages.** The op-amps and the headphone amplifier have their own ±9 V regulators, and the converters
  their own +9 V. The control table lists INPUT LEVEL, and MAIN OUT on the OUT1-2/MASTER route, as analog volume
  controls (the microcontroller also reads MAIN OUT). The input has a **hardware limiter**, switched by the LIMIT
  button. The unit null tests' calibration fit estimated about 10 Hz of AC coupling on the output (A-F014).

## What Pioneer got right

- **A clean digital core.** It is float throughout and never clips internally. Every gain change is ramped, so
  there is no zipper noise. On the surveyed unit, audio ran in 64-frame periods at 44.1 kHz (about 1.5 ms), with the
  audio thread on its own core ([subsystems/audio-io.md](subsystems/audio-io.md)).
- **Real analog circuitry where it matters most.** Pioneer put actual Prophet-6-derived filters after the
  converters instead of modelling them in software, and left the low-pass knobs fully analog.
- **A good resampler** with sensible pitch-down voicing.
- **Its own effects.** The reverb is not JUCE's Freeverb. Its core class is named `Reverb9NXSBase` (F121, F122),
  which suggests it descends from the DJM-900NXS reverb (*guess*, from the name alone).
- **Headroom by design:** a fixed −6 dB before every DAC (F111). How much headroom that leaves depends on the
  converter's scale (SS-H01).

## What the people involved have said

Short quotes, attributed. The sources are linked.

- **Dave Smith** on the filter, compared with the Prophet-6's: it "definitely sounds the same, since it is the
  same!" He described the design idea as a "digital front end, softened (warmed, fattened, whatever) by the analog
  filters!" and said resonance was limited so the filters would not oscillate on stage
  ([CDM, April 2016](https://cdm.link/2016/04/we-talked-to-dave-smith-about-those-pioneer-sampler-filters/)).
- **Dave Smith**, in the announcement: "The Prophet filters add real analog warmth to the TORAIZ SP-16"
  ([Sequential](https://sequential.com/2016/04/dsi-pioneer-dj-collaborate/)).
- **Thomas-Ryoma Montpetit**, Pioneer DJ's planner for the SP-16 (paraphrased from a Japanese interview): the filter
  uses the Prophet-6 circuit but was retuned for a sampler, on the condition that it keep its feel as an instrument
  ([Ikebe Gakki](https://www.ikebe-gakki.com/web-ikebe/pdj-toraiz-sp-16/index2.html)).
- **KiNK**, an artist who used the SP-16 during its development: it "gets really interesting when you push it to the
  extreme" ([DJ Mag](https://djmag.com/tech/pioneer-toraiz-SP16-kink)).
- **The DJM-V10 engineering interview** (2019) is about the mixer, not the SP-16, but Montpetit is one of the
  interviewees. It sets out Pioneer's approach to sound. Hamada, the audio-circuit engineer, places sound on two
  axes (warm ⇔ cool/clear, and stereo/resolution ⇔ mono/dense/solid). He says the D/A converter accounts for no more
  than about 20 % of the final sound, and that the final tuning is done by ear
  ([Higher Frequency, parts 1–7](https://higher-frequency.com/highlight/pioneer-dj-djm-v10-interview-eng)).
- No public statement by a Pioneer engineer about the SP-16's digital engine, converters or analog output design was
  found.

**Where the SP-16 sits on Hamada's axes** (*guess*; Pioneer never placed it publicly). Its digital core is clear
and fully stereo. With the analog filter and DRIVE in use, it moves toward warm and dense, which matches the
"analogue warmth and presence" in Pioneer's
[product copy](https://www.pioneerdj.com/en/product/production/archive/toraiz-sp-16/black/overview/).

## Open questions

- Whether the master converter's noise shaper is on, and its scale and clip point (SS-H01).
- Whether an analog stage undoes the −0.5 polarity flip (F111, *guess*).
- What high DRIVE does to the sound: converter clipping or filter saturation (not measured).
- M.TMP compared with recordings from a unit (A-H015), and the analog filter's round-trip latency (F191).
- A measured frequency response of the outputs. So far only an estimate of the AC coupling, about 10 Hz, exists.
- How resampled takes are saved (format and bit depth).
