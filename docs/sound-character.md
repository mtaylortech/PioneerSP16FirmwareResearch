# What shapes the SP-16's sound

2026-12-17

From the firmware 1.60 research (effects, sample player, subsystems), the service manual, and public statements by the people who built it. Finding IDs point to the ledgers in the PioneerSP16FirmwareResearch repo (`research-notes/F-effects`, `AE-sample-player`, `SS-subsystems`). Nothing here was newly measured; the SP-16 was not touched.

## The short answer

- **The code is mostly a clean, transparent pipe.** 32-bit float throughout, unity-gain bus sums, smooth 100-sample gain ramps, no master EQ, no exciter, no saturator, no limiter on the main bus (F095–F114). With TIME STRETCH OFF, pitch 0, FX off and the filter open, the software passes your sample essentially untouched.
- **The character people hear comes mostly from hardware:** the Dave Smith / Prophet-6 analog filters (discrete, stereo, analog pots), the AKM converters and the analog output stages.
- **There is no hidden “special sauce” in the code.** The one place the code does colour the sound on purpose is the **pitch engine**: pitching down darkens and slightly quiets a sample by a fixed law, and pitching up aliases. That is real, audible, and very “hardware sampler” in feel.
- **The real design win is the hybrid architecture:** a clean digital front end feeding a genuine analog filter, with the filter’s cutoff and resonance knobs wired as analog controls, not digitised.

## How much does software contribute?

It depends entirely on what you are doing. A rough guide:

| Use | Who shapes the tone | Why |
|---|---|---|
| Sample at pitch 0, TIME STRETCH OFF, FX off, filter open | Hardware almost entirely | Engine is near bit-transparent at ratio 1; mix is unity gain; only DAC and analog stages colour it |
| Pitched down (OFF mode) | **Software, clearly** | Built-in low-pass and level drop in the resampler (A-F005–A-F008) |
| Pitched up (OFF mode) | **Software, clearly** | No anti-alias filter; octave-up is plain decimation, so aliasing (A-F005–A-F008) |
| M.TMP (master tempo) | Software | Time-domain splice stretcher plus a linear resampler (A-F022–A-F031) |
| RESMPL | Software | Same resampler as OFF, varispeed to tempo (A-F020, A-F021) |
| Analog filter on | Hardware | Prophet-6-derived VCF; code only routes and sets the Drive gain |
| Insert / Master / Send FX | Software | Pioneer’s own effect designs (F019–F131) |
| Hot mixes, Drive up | Mixed | Code never clips internally; clipping happens at the converter or in the analog filter |

## Where the code does push the sound

### 1. Pitch-down darkening and level drop (the biggest one)

The OFF-mode engine (`TimeStretchScratch`, used for one-shot drums by default) is not a neutral resampler (A-F005–A-F008, `docs/sample-player/README.md`):

- It interpolates on a 2× half-band grid (23-tap FIR) with a 4-point cubic. That is better than linear: on the unit, the model nulled at −42.5 dB at +7 semitones versus −33.7 dB for linear interpolation (A-F014).
- **Below ratio 1 (pitch down) it switches in first-order recursive low-pass sections and a gain law.** At −12 semitones the level drops to about 0.867 (≈ −1.2 dB) and the top end rolls off. Past an octave down a third section is added. On the unit, the −12 take needed no gain correction against this model while the alternatives needed 0.86, which supports the gain law (A-F014, `likely`).
- Effect on tone: pitched-down drums come out **rounder, darker and a touch quieter** by design, never brittle. This is the closest thing to deliberate “voicing” in the code.

### 2. Pitch-up aliasing

- Above ratio 1 there is no anti-alias filtering beyond the half-band grid. At exactly +12 and +24 semitones the engine is plain decimation (A-F005–A-F008).
- Example from the study: a 15 kHz sine at +12 semitones comes out as a 14.1 kHz alias only 0.88 dB down.
- Effect on tone: pitched-up material gets **brighter and grittier**, the classic crunchy-sampler sound rather than a clean modern one.

### 3. Small hit-to-hit variation

- The resampler’s fractional read position, gain and filter state carry from one voice to the next on the same track (A-F015, A-F016, A-F018). Two hits of the same pad can start at a different sub-sample phase depending on what played before. At octave ratios that changes which samples are kept, so brightness can vary slightly between hits. Almost certainly a side effect, not intent, but it adds a tiny bit of life.

### 4. Master tempo (M.TMP)

- Not a frequency-domain stretcher: it is a time-domain splice engine that jumps to a correlation-searched position every 640 or 1,280 samples and crossfades, plus a **linear** resampler for pitch (A-F022–A-F031). Expect the usual splice artefacts on sustained material and less top-end accuracy than OFF mode. Not yet compared against unit recordings.

### 5. Gain staging and headroom

- Tracks sum at gain 1.0 with **no headroom scaling** (F098). Pan is a linear balance law with **0 dB at centre** (no −3 dB pan dip) (F097). Faders reach +6 dB (F096).
- Every DAC channel gets a fixed **×−0.5**: −6 dB and a polarity flip (F111). So the float mix has 6 dB above full scale before the converter would clip. That the flip is undone by an inverting analog stage is a guess (F111).
- No limiter or soft clip anywhere on the CPU path (F106, F109). If you push it, the clip is a **hard clamp in the float-to-integer converter**, not a musical saturation.
- The master converter can round plainly or use **first-order error feedback** (a simple noise shaper, effectively dither-like). Which one is active, and the exact scale, is still open (SS-F06, SS-H01). That one setting decides the exact clip point and the noise floor shape.

### 6. Drive is digital gain into the analog filter

- The DRIVE knob is read by the panel microcontroller and applied in software: gain 1 + 3·(i/1023)², 0 to +12 dB, before the DAC that feeds the analog filter (F107; service manual: `AD_DRIVE`). So “drive” pushes a hotter signal into the Prophet-6 filter’s input, and at the top of the range with loud material it can also reach the converter’s hard clip first. Which of the two you hear at high Drive was not measured (inference).

### 7. Transient quirks (not tonal, but audible)

- 2-band EQ: a one-time dip to a gain of 0.51–0.82 (about −5.8 to −1.7 dB) for 1.5–3.6 ms on a slot’s first switch-on, measured on the unit (F228, H030).
- Insert compressor starts 147 samples late after activation (F148).
- Switching the analog filter route: a 256-sample fade down and up, not a crossfade (F187). Output selectors: 128 + 128 samples (F209, F212).
- These are clicks and dips at moments of change, not a bias in the steady sound.

### 8. Resampling and live sampling

- Resampling records the master at **+0.5 gain (−6 dB)** (F109, SS-F14). Live takes are saved as **44.1 kHz 16-bit** WAV (SS-F12); how resampled takes are saved has not been traced. So bouncing inside the box may lose a little resolution and level each generation. Small, but it is a code-level choice.
- The line input is always phase-inverted in code (SS-F08), presumably to match an inverting analog front end.

## Where the sound really comes from: hardware

From the SP-16 service manual (section 6.2) and public statements:

- **Analog filters.** Two discrete voltage-controlled filters by Dave Smith Instruments: a 4-pole resonant low-pass and a 2-pole high-pass, from the Prophet-6, in stereo (Sequential, CDM). Low-pass resonance was limited so it cannot self-oscillate; high-pass resonance is fixed.
- **The low-pass cutoff and resonance knobs are analog**, not read by a microcontroller (“Microcomputer uncontrolled (Analog volume)” in the manual’s control table). Sweeps are continuous, with no stepping. The high-pass cutoff goes through the panel MCU and a DAC7811 multiplying DAC.
- **Routing in hardware.** On the master, the main output DAC feeds the filter through a hardware selector (`SEL_x THRU/DSF`). On a track, the signal leaves through its own DAC (AK4452), passes the filter and comes back through an ADC (AK5386), with ×2 gain in code. The digital side adds no block delay to that loop (F189); the analog round-trip latency is unknown.
- **Converters.** AKM throughout: AK4458 8-channel DAC for outputs 1–8, AK4452 for headphones and filter send, AK5386 ADCs for the input and filter return. Clock 22.5792 MHz (44.1 kHz family, so no sample-rate conversion).
- **Analog stages.** Separate ±9 V regulators for op-amps, converters and headphones. MAIN OUT and INPUT LEVEL are analog volume controls. There is a **hardware input limiter** (the LIMIT button). The output’s ~10 Hz AC coupling was seen in the unit null tests (A-F014).

## What Pioneer got right

- **A clean digital core.** Float everywhere, no internal clipping, smooth ramps on every gain (no zipper noise), and 64-frame blocks at 44.1 kHz (about 1.5 ms) on a dedicated real-time core (SS-F03, SS-F07).
- **Real analog where it counts.** They put an actual Prophet-6 filter after the converters rather than modelling one, and left its main knobs analog.
- **A better-than-cheap resampler** with a musically sensible pitch-down voicing.
- **Their own effects**, not stock library code. The reverb is not JUCE’s Freeverb; its core class is named `Reverb9NXSBase`, which suggests DJM-900NXS lineage (F121, F122; the lineage is a guess from the name).
- **Sensible headroom:** a fixed −6 dB before every DAC.

## What the people involved said

- **Dave Smith** (CDM, April 2016): the SP-16 filter “definitely sounds the same, since it is the same!” as the Prophet-6; analog character comes from “all the non-linearities, distortions etc of the specific design”; the concept is a “digital front end, softened (warmed, fattened, whatever) by the analog filters!” He also said resonance was limited so the filters would not oscillate on stage. [CDM](https://cdm.link/2016/04/we-talked-to-dave-smith-about-those-pioneer-sampler-filters/)
- **Dave Smith** (Sequential announcement): “The Prophet filters add real analog warmth to the TORAIZ SP-16.” [Sequential](https://sequential.com/2016/04/dsi-pioneer-dj-collaborate/)
- **Thomas-Ryoma Montpetit**, Pioneer DJ’s SP-16 product lead (Ikebe Gakki interview, Japanese): the filter uses the Prophet-6 circuit but had to be retuned for a sampler, on the premise of not losing the instrument feel. [Ikebe Gakki](https://www.ikebe-gakki.com/web-ikebe/pdj-toraiz-sp-16/index2.html)
- **KiNK**, the artist who worked with Pioneer during development: sound quality is great like other modern machines, but it “gets really interesting when you push it to the extreme”; he uses the filters as a radical EQ and character effect. [DJ Mag](https://djmag.com/tech/pioneer-toraiz-SP16-kink)
- **The DJM-V10 interview** you linked is about the mixer, not the SP-16, though Montpetit (who planned the SP-16) and Hamada are on the team. It is still the clearest statement of Pioneer’s sound philosophy: Hamada says the D/A converter is no more than about 20% of the final sound, that they auditioned around 20 capacitor types, and that “we must rely on our own ears” because SNR and THD cannot predict sound. The SP-16 is mentioned only once, by Sugai, as a product after which some users asked for more sound pressure. [Higher Frequency, pages 1–7](https://higher-frequency.com/highlight/pioneer-dj-djm-v10-interview-eng)
- I found no public statement from Pioneer engineers about the SP-16’s digital engine, converters or analog output design.

## Still open

- Whether the master converter’s noise shaper is on, and its scale and clip point (SS-H01).
- Whether the −0.5 polarity flip is undone in analog (F111).
- What high Drive actually sounds like: converter clip versus filter saturation (not measured).
- M.TMP against unit recordings, and the analog filter’s round-trip latency (A-H015, F191).
- A measured frequency response of the outputs; only the ~10 Hz AC coupling is known.
