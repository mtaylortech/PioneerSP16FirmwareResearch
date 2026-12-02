# Cycles 041–042 (2026-11-14): the last two effects cycles, in plain English

> **Editor's note.** A short summary written for this repository from the research workspace's cycle notes for cycles 041 and
> 042 (not published). These were the last two cycles of the 1.60 DSP-effects milestone; after cycle 042 no `open` hypothesis
> was left and the research stopped for documentation. The evidence is in the [findings ledger](findings-ledger.md)
> (F206–F213) and the [hypothesis table](hypotheses.md) (H029, H057, H102–H106). Labels are as recorded there.
> "In emulation" means: the real 1.60 code was run one function at a time in an emulator, with stand-ins for its
> surroundings. Nothing in these cycles was checked on a real SP-16.

## Cycle 041 — the effect models no longer depend on the computer's maths library (H029, confirmed)

**Question.** Several effect models (LoFi, multi-mode filter, 2-band EQ) computed their filter coefficients with the host
computer's `tan`, `pow` and `log10f`. Those can round differently from the SP-16's own library (glibc 2.13), which left a small
risk that a model would differ from the device for some setting (the caveat in F044).

**What was done.**
- Every maths-library call in the models that can reach the audio or a coefficient was listed and matched to the 1.60 call
  it stands for.
- The real 1.60 `libm.so.6` routines were run in emulation on about 67,000 arguments (worker and critic together), including
  hard cases very close to a rounding tie.
- Six models (LoFi, multi-mode filter, 2-band EQ, Performance-FX LoFi, the `EffectBase` wrapper, Phaser) were switched to the
  project's own routines: correctly rounded `tan`/`pow`/`exp` (`crmath.py`) and an fdlibm `log10f`.
- 62,000 random settings were pushed through both the emulated 1.60 coefficient routines and the updated models.

**Result** (F206–F208, `confirmed`, emulated-runtime).
- The 1.60 double `tan`, `pow` and `exp` returned the correctly rounded result on every argument tested. The 1.60 `log10f` is
  the classic fdlibm version (not correctly rounded in about 15 % of cases), and the own fdlibm port matches it every time.
- With the new routines, the models match the emulated 1.60 coefficient routines in all 62,000 settings, and every earlier
  bit-exact test still passes unchanged.
- The old host-library models had in fact been right too (0 wrong 32-bit coefficients; 2 one-unit differences in a stored
  double out of 6,000), so no published result changes. The point is that the models are now portable: the same output on
  any computer. The F044 caveat is closed for these models.

**Limits and loose ends.**
- The own `pow` is not correctly rounded on exact ties. The models never produce such inputs (`likely`, argued, not proved
  exhaustively).
- The Phaser model fails at a 22.05 kHz sample rate (a range limit of the `tanf` port; the device runs at 44.1 kHz) — H102,
  deferred.
- One more firmware `tan` call belongs to a filter routine that no modelled effect uses — H103, deferred (`guess`).

## Cycle 042 — the headphone output and the main-output selector (H057, refuted as worded)

**Question.** How the headphone signal is built: the hypothesis said the headphone stage *mixes* the main output with chosen
cue pairs, then crossfades with the audio input and applies the headphone volume. And how the main output chooses between
the master bus and an assignable output.

**Result** (F209–F213, `confirmed` unless marked, static and emulated-runtime).
- **The headphone source replaces, it does not mix.** A selector picks *one* source pair and puts it in place of the
  headphone channels. Sources: CueMaster, Cue1-2, Cue3-4, Cue5-6, Cue7-8, or a single channel Cue1…Cue8 copied to both ears.
  The copy of the main output after the master fader is *never* selected in 1.60 (`likely`); "CueMaster" takes a different
  input pair, *guessed* to be the main output after the analog filter (H104).
- **The three short gates act on monitor signals**, not on cue pairs. Three monitor pairs from the recording/monitor unit
  are added at full level and muted only when the source is CueMaster, with 44-sample linear fades. Their exact identities
  (preview, metronome, input monitor?) are a `guess` (H105).
- **An audio-input crossfade exists but is likely never used**: a 1 ms linear crossfade to the audio input, whose only caller
  found passes "off" (`likely` dormant, H105).
- **Headphone volume**: the 128-step volume table also used for track send levels, times 0.5 (step 127 = gain 1.0), with a
  100-sample ramp.
- **What the user can choose**: the output-settings "HP CUE" menu offers 10 sources in the "M + 6ch" output mode and 12 in
  "8ch". Switching modes corrects a source that the new mode does not offer.
- **Main-output selector**: "Master" sends the master bus to the main output, "4Assign" sends the multi-track unit's outputs 6/7
  (an assignable output pair) instead. Every source or mode change is a short dip: 128 samples fade-out, then 128 samples
  fade-in. Re-selecting a source in the middle of its fade-out leaves silence until the next change (a quirk, shown in
  emulation and statically).
- A Python model (`tools/fx/headphone_mix.py`) reproduces the emulated headphone stage bit for bit (1.28 million samples across
  the worker and critic runs, 0 mismatches), given stand-ins for the monitor signals.
- A side observation: one headphone input is fed from two places, so the left audio-input channel *likely* leaks into the
  Cue7-8 right / Cue8 source (H106).

**Why "refuted".** The central claim (the main output is mixed with the cue) is wrong; the rest of the hypothesis (three
44-sample gates, the crossfade, the volume law, who chooses the source, the main-output selector) was right in substance.

## Where this left the effects work

With cycle 042, every hypothesis in the milestone's core list was settled. The whole effects and mixer path, from each track
to the outputs, is reconstructed and modelled bit-exactly in emulation; see
[`docs/effects/signal-flow.md`](../../docs/effects/signal-flow.md) and [`docs/effects/numerics.md`](../../docs/effects/numerics.md).
The remaining gaps are listed in [`docs/open-questions.md` → Effects](../../docs/open-questions.md#effects). An independent
review of the milestone followed: [review-2026-11-15.md](review-2026-11-15.md).
