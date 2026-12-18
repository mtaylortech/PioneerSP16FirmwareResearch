# Sample player hypotheses (firmware 1.60)

> **Editor's note (publication).** Scrubbed copy of the working list behind
> [docs/sample-player/](../../docs/sample-player/README.md). Statuses as of 2026-12-16, after the worker/critic
> loop's review of the emulated findings (A-H000). Findings are in [findings-ledger.md](findings-ledger.md).

Milestone: **reconstruct the 1.60 sample player** (what one sample track does from a voice
start to the TrackUnit input) to the same standard as `docs/effects/`: signal flow, every
parameter law, object layout, 1.60 addresses, lifecycle, and a pure-Python model that is
bit-exact to the emulated 1.60 routine. Then check the models against a physical unit.

Drafted 2026-12-16 from this repository as published that day,
`symbols/labels-1.60.csv` and RTTI/strings in the 1.60 `EP085_Main_R`
(SHA-256 `3d1392a6…5464`). Every address is a 1.60 address. IDs use the prefix **A-H**
(audio engine) so they don't collide with the effects `H0xx` or sequencer `S-H0xx` IDs.

## Starting point (already known)

- One voice per track: `PlayerUnit` (ctor `0x162f10`, vt `0x84a788`, render slot 5
  `0x167c00`) with one time-stretch engine and one `Amplifier` (S-F049).
- Voice onset law: FULL heard at 64·b + o + 44 (S-F050), last trigger per block wins (S-F051).
- **Tested domain only:** pitch 0, loop off, PPM time-stretch mode 0 (Scratch engine,
  cubic render `0xe0d10`), infinite hold, linear curves, no LFO, sample end never reached
  (S-H039, S-H033).
- Model: `tools/seq/voice_trigger.py`; harness `tools/seq/verify/H011_voice_trigger.py`.

## New leads found while drafting (not yet checked)

- **Three time-stretch engines**, by RTTI: `dsp::TimeStretchScratch`, `dsp::TimeStretchScan`,
  `dsp::TimeStretchFGPR`, base `dsp::TimeStretch` (has `updateParameterTabels(long,long,long&,long&)`),
  manager source `Source/Audio/DSP/Float2/TimeStretch/dsp_TimeStretchManager.cpp`, and a
  multithreaded manager string `@@TimeStretchManagerMT`.
- Player setters, named by their task RTTI: `setStretchModePitchSpeed_PUnit(IPlayer::enum_TimeStretchMode, int, float)`,
  `setPitchCent_PUnit(int)`, `setReversePlay_PUnit(bool)`, `setLoopMode_PUnit(bool)`,
  `setLoopStartSamples_PUnit(int,int)`, `setStartSamples_PUnit`, `setEndSamples_PUnit`,
  `setSyncMode_PUnit(bool)`, `setQuantOffset_PUnit(int)`, `setVelocity_PUnit(int)`,
  `setNowPlayPositionSamples_PUnit(int)`, `setAttackCurve_Linear_PUnit` / `setReleaseCurve_Linear_PUnit(Amplifier::eCurveSetting)`.
- Labelled bodies: setPitchStart `0x1648c4` / setPitchChange `0x1648d4` (clamp ±2400 cents,
  ±1200 in mode 2), setStartSample `0x16556c`, setEndSample `0x1656a0`, setLoop `0x1658e0`,
  setVolumeIndex `0x1642a4`, envelope index → time `0x348898`, volume index → gain `0x3492f8`.
- Error string `PlayerUnit::processFloat2Block( TimeStretch is Not Ready. DANGER!!! TrID=%d)`.
- UI: Glide widgets and MIDI CC #5 / #65 (glide time, glide on/off).
- The survey's `AudioWorkerSC3` / `AudioWorkerSC4` threads (cores 2 and 3, ~12–14 % each)
  may be the `TimeStretchManagerMT` workers rather than graph halves (`guess`). **Withdrawn (review,
  2026-12-16):** `TimeStretchManagerMT` and `…Scratch` are gain-ramp objects, not workers (A-F001, A-F004).

## Hypotheses

Status: `open` / `testing` / `confirmed` / `refuted` / `deferred`. Ordered by value.
"Bit-exact" = bit-exact against the 1.60 routine run in single-function or multi-function
emulation, as in the effects work. Each row's success criteria must all hold to confirm it.

| ID | Status | Hypothesis | Test | Success criteria |
|---|---|---|---|---|
| A-H000 | confirmed (review done 2026-12-16): A-F001–A-F008, A-F015 emulated part and A-F016 confirmed with revisions; new A-F017, A-F018 | The emulated findings from the first session hold when re-derived and attacked. | Worker/critic loop: the worker re-derives each claim with its own run; an independent critic re-runs it on held-out cases and plants errors. | Only critic-confirmed claims are promoted; bit-exact claims are checked on held-out pitches and ≥ 3 signals. |
| A-H001 | confirmed (A-F001, A-F002, A-F009; reviewed): OFF = 0 and RESMPL = 1 render through Scratch, M.TMP = 2 through FGPR; Scan never ran; audio of modes 1/2 open | `IPlayer::enum_TimeStretchMode` has three values that select Scratch, Scan and FGPR, and the PPM mode at `+0x7c` (S-H033) is this enum. The TRACK screen's time-stretch setting writes it through `ModelInterface::setTimeStretchValue`. `likely` | Static: decode `setStretchModePitchSpeed_PUnit`'s task body and the TimeStretchManager's engine selection; follow `setTimeStretchValue` to PPM+0x7c. Unit: set each mode on screen with the injector and read PPM+0x7c over SSH. | Every enum value is tied to one engine class by a code path (address list). The on-screen label for each value is read from a screen grab. No mode value is left unexplained. |
| A-H002 | confirmed (A-F003, A-F005–A-F008; reviewed, with revisions): not a plain cubic; 2× half-band grid + cubic + recursive pitch-down sections; bit-exact for mode 0, constant pitch, forward, with NEON flush-to-zero (scratch_persistent.py has it; scratch_engine.py does not). Open: reverse, pitch changes mid-voice, unit check | Pitch in Scratch mode is plain resampling: the read position advances by 2^(cents/1200) per output sample, and `0xe0d10` interpolates with a 4-point cubic whose constants come from the static initialiser `0x12cd0`. `likely` | Emulate the real PlayerUnit render on a synthetic sample at pitch −2400, −1200, −700, −1, 0, +1, +700, +1200, +2400 cents. Fit the step and the kernel. | A Python `scratch.py` matches every output frame as raw bits for ≥ 9 pitches × 3 signals (impulse, sine, noise). The kernel type (Catmull-Rom, Hermite, Lagrange or other) is named. The +1 first-frame offset from S-F050 is explained by an instruction. |
| A-H003 | confirmed (2026-12-16; reworded: is Scan ever selected, and how does RESMPL's tempo sync drive the Scratch path?): Scan never renders (A-F019); RESMPL speed is one per-block value clamped 0.25…4.0 (A-F020); RESMPL output bit-exact, reverse included (A-F021). The original grain-stretcher hypothesis below is moot | Scan is a time-domain overlap-add stretcher (fixed grain, crossfaded) that keeps the tempo-synced length while pitch changes. `guess` | Decompile the Scan class's render and parameter-table routine; emulate with pitch and speed sweeps; measure grain length, hop and window. | Grain size, hop, window shape and the pitch/speed → hop law written as formulas. Model bit-exact on ≥ 3 signals × ≥ 6 settings. |
| A-H004 | confirmed (2026-12-16, two loop cycles): a time-domain splice stretcher plus a linear-interpolation resampler, not a granular or frequency-domain engine; whole engine bit-exact from voice start in emulation (A-F022–A-F031); by instruction count it is not the most expensive engine (A-F027). Not exercised: voice-start reset, index 0 → 1 switch, reverse, end of source | FGPR is the third stretcher (name suggests a granular or pitch-preserving method) and is the most expensive per voice. `guess` | As A-H003, plus count cycles per block in emulation for each engine at the same settings. | Algorithm named and modelled bit-exact on ≥ 3 signals × ≥ 6 settings, or a documented reason why bit-exact is out of reach (for example, threaded scheduling), with a tolerance-based match instead. Relative cost of the three engines measured. |
| A-H005 | confirmed (2026-12-16, loop cycle): not-ready = the sample reader has no source; that block is exact zeros and the voice is held one block; no cross-thread hand-off inside one track's player work (A-F032–A-F034). The premise (stretch workers) was already withdrawn (A-F001, A-F004) | `TimeStretchManagerMT` runs stretch work on worker threads, and those are the survey's `AudioWorkerSC3/SC4`. The `TimeStretch is Not Ready` path outputs silence for that block rather than stalling. `guess` | Static: find the thread creation and its name strings; follow the hand-off between the ALSA callback and the workers. Unit: read `/proc/1717/task/*/comm` and per-thread CPU while 1, 4, 8 and 16 tracks play in each stretch mode (injector-driven). | The worker threads are named and tied to the code. The not-ready branch's output is shown in emulation. Per-thread CPU vs track count and mode recorded on the unit. |
| A-H006 | confirmed (2026-12-16, loop cycle): sample BPM from `0x15d630` (`.wav.dat` bars × 4 at a fixed 44,100, accepted 30–440.2, else 0; or a power-of-two estimate ≤ 180 BPM); per-block speed bit-exact end to end (A-F039–A-F041); unit reading A-F010 consistent | Sync mode (`setSyncMode_PUnit`) sets playback speed from project BPM ÷ sample BPM, the stretch engine absorbs it, and pitch is independent of it. `likely` | Emulate with sync on at several BPM ratios; read the speed float passed to `setStretchModePitchSpeed_PUnit`. | Speed formula written and checked against ≥ 10 BPM ratios. Model reproduces the output bit-exact in Scratch mode, and in the other modes once A-H003/A-H004 land. |
| A-H007 | confirmed with revisions (2026-12-16, loop cycle, OFF mode, forward): length not end, loops < 128 frames ignored, exclusive end, fraction carried, no crossfade, split-block fraction quirk; loop off: frames past the end play unless one lands on it, Amplifier untouched (A-F043–A-F047) | Start, end, loop start and loop mode are sample indices; a loop wraps at end back to loop start with no crossfade; with loop off the voice stops (and the Amplifier closes) at end. `likely` | Emulate across the start/end/loop matrix, including end < start, loop start outside [start, end], and sample length edges. | Wrap and stop behaviour modelled bit-exact for ≥ 50 cases, including the edge cases. Any crossfade or click-suppression ramp is measured and modelled. |
| A-H008 | confirmed (2026-12-16, loop cycle, OFF mode): starts at the region end; reverse loop end start + end − loop start with its own 128 gate; exclusive wrap below loop start; re-entry at the end below frame 0; toggle disables the loop for a block (A-F048–A-F052). Retrigger while sounding not modelled | Reverse play reads from end towards start and interacts with loop by wrapping at start back to the loop end. `guess` | Same harness as A-H007 with reverse on. | Reverse read order and loop interaction bit-exact for ≥ 30 cases. First-frame offset in reverse established. |
| A-H009 | confirmed (2026-12-16, loop cycle): curve 0 linear, non-zero cubic in double; hold shares the attack counter; index 127 endless; closed-form time tables; 0.76454 = volume(100) (A-F053–A-F057) | The Amplifier's non-linear curves (`eCurveSetting`) are fixed shapes (for example exponential or logarithmic) applied to the attack and release ramps, and the hold stage ends after the hold index's time and then releases. `likely` | Emulate `0xc9068` with each curve setting and finite hold; dump the gain per frame. Read `0x348898` / `0x3492f8` tables for every index. | Each curve has a closed-form or table law, bit-exact on every frame. Hold-to-release transition modelled. `voice_trigger.py` extended to all curve settings and finite hold. Includes the values of the envelope-time and volume tables, so a reader without the binary can reproduce them, and where the Amplifier factor 0.76454 comes from (2026-12-16). |
| A-H010 | confirmed with revisions (2026-12-16, loop cycle): velocity is the volume index, no separate gain or curve beyond the volume law; lock 4 replaces it on some trigger types; clamp(volume + LFO) latched at the Amplifier trigger (A-F058–A-F061). Unit −12.0 dB (A-F106) vs emulated −9.46 dB open | Velocity (`setVelocity_PUnit`) and the volume index scale the voice before the Amplifier, with a fixed velocity curve. `guess` | Emulate with velocity 1…127 and volume index sweep; log gain. | Velocity → gain and volume index → gain laws modelled bit-exact. Interaction with the lock-4 volume (S-H039) stated. |
| A-H011 | refuted (2026-12-16, loop cycle): no glide reaches a sample track in OFF mode; CC 5 / 65 and the Glide widget belong elsewhere; the 1/512 smoother is never engaged (A-F062–A-F064) | Glide (MIDI CC #5 / #65, Glide widgets) is a linear-in-cents pitch ramp from the previous note's pitch over the glide time, applied on HALF or legato triggers. `guess` | Find the glide writers and the pitch-ramp code; emulate two successive triggers with glide on. | Glide law (shape, time base, which trigger types it applies to) modelled bit-exact. |
| A-H012 | confirmed (2026-12-16, loop cycles, two parts): once per block before the PlayerUnit; speed, sync, depth, phase and block-value laws; every destination; lifecycle; agrees with the unit readings (A-F065–A-F074) | The track LFO (`LfoProcessor`, waveforms incl. `TriangleWave` and `UpSawtoothWave`) modulates player pitch and volume per block (not per sample), with rate from `speedRemap 0x134fc4`. Covers S-H032 and part of H068. `likely` | Emulate `LfoProcessor` with each type, speed, sync, depth and destination; log the value fed to the PlayerUnit each block. | Every LFO type's waveform and the speed/sync laws modelled bit-exact. Update rate (per block or per sample) and the destination list established. Player-side effect of an LFO on pitch and volume bit-exact. Widened (2026-12-16): a full LFO description, with every waveform, the rate and depth laws, sync, retrigger modes, every destination (pitch, volume, filter, FX) and the mono oscillator path. |
| A-H013 | confirmed (2026-12-16, loop cycle): groups −1…7; lowest triggering track of a group wins; others get the 44-sample close from frame 0 of the block (A-F075–A-F078) | Choke groups (`TrackUnit::setChokeGroup`) close other tracks' voices in the same group using the same 44-sample close as a retrigger. `guess` | Emulate two tracks in one choke group; trigger one while the other sounds. | Choke timing and fade measured on every frame and added to the model; group range and default established. |
| A-H014 | confirmed (2026-12-17, loop cycle): .wav/.aif(f) PCM 16/24-bit, 1–2 ch, x = int × 2^−(n−1) at read time; non-44.1 kHz refused at load, not resampled; 64.0 s per sample, 256 MiB shared pool (A-F079–A-F083) | Sample decoding before the player (`AbstractReader`, BufferedAudioSource `0xbfbe8`, converter `0xbc290`) turns 16- and 24-bit WAV/AIFF and other sample rates into 44.1 kHz float with no resampler beyond what the stretch engine does. `guess` | Load test files of each format and rate through the real read path in emulation; compare the float samples. | Each supported format's conversion law stated and modelled bit-exact; behaviour for non-44.1 kHz files established (resampled at load, at play, or not at all). Includes accepted formats, bit depths, sample rates and memory limits (2026-12-16). |
| A-H016 | confirmed (2026-12-16, loop cycle): one persistent object per track, bit-exact on random 2–6-voice sequences incl. reverse; snap on the signed ratio; mid-voice pitch change dropped; stop / sample end / mode-change field table (A-F035–A-F038) | The Scratch engine is one persistent per-track object: the read fraction (A-F015), the tone-section states, the gain smoother and the ratio memory (+0x4c) all carry from one voice to the next, and nothing in the trigger path resets them. `likely` | Emulate sequences of voices with different pitches and gaps (including a voice that reaches the sample end, and a stop), dump the engine object before each trigger, and model it as a stateful object. | The stateful model is bit-exact over ≥ 50 random voice sequences, and every field that is or is not reset by trigger, stop and sample end is listed. |
| A-H015 | testing (A-F013, A-F014, A-F015) | **Unit check.** The models above reproduce what a physical SP-16 outputs for the same pad, sample and settings, within the analogue path's noise. | Cable the SP-16 main outputs to the audio interface once. Load test samples, set parameters and trigger pads with the injector, record, and null-test against the models (with gain and latency aligned). | For each confirmed hypothesis, residual after alignment ≤ −60 dBFS (or a documented reason: DAC filter, analogue noise). At least one recording per stretch mode, pitch sign, loop and reverse. Checks to add (2026-12-16): the 44-sample onset (S-F050), the double step-0 overshoot (S-F047), the PEQ start-up dip (H030). **First checks (2026-12-16, third session):** the 44-sample fade and hand-over hold in the output (S-F061); the pattern-switch check was inconclusive (S-sequencer ledger); no PEQ dip seen, inconclusive (F225). Status left as recorded. |
| A-H017 | confirmed (2026-12-17, loop cycle): no crossfade in the PlayerUnit output; 44-sample Amplifier close from the scene offset, swap to the new scene at offset + 44 (A-F089–A-F093); a mixer-level ramp not ruled out | The scene crossfade fields PlayerUnit +0x1b4/+0x1bc, outside the sequencer's emulated domain (S-H039), act on the voice output. | Emulate scene changes with the voice sounding; log the fields and the output. | The law (shape, time base, trigger) bit-exact in emulation, and its interaction with the Amplifier stated. |
| A-H018 | confirmed (added and tested 2026-12-17, loop cycle; owner question from A-F106): VOLUME is the mixer fader table, VELOCITY the Amplifier law; all unit ratios matched within 0.05 dB (A-F084–A-F088; the unit side reached the same result in round 11, A-F170, A-F171) | Track VOLUME (CC 7) and note VELOCITY (CC 26) are separate gains: VOLUME the TrackUnit fader, VELOCITY the voice's volume index. | Trace both CC handlers, emulate both laws, compare with the owner's unit ratios. | Both laws bit-exact; every unit ratio within ±0.05 dB; swapped tables fail. |
| A-H019 | refuted in part (2026-12-17, loop cycle): the TrackUnit does ramp on a scene change: volume, pan and send over 100 samples from the scene offset; the rest of the chain and post-player mute confirmed (A-F094–A-F098) | The voice reaches the outputs through the track chain (pan, mute, fader, send, sum) and the TrackUnit adds no ramp of its own on a scene change. | Real PlayerUnit inside the real track block across scene changes; mute lifecycle; negative search with a planted positive. | Bit-exact on all outputs; alternatives fail. |
| A-H020 | confirmed (2026-12-17, loop cycle): copy at (b, o + 44), lead 64 − o for any sample, pitch or velocity; none for o ≥ 20 (A-F099–A-F100) | The unit's step-0 pre-echo (S-F063) is the double step 0 rendered by the PlayerUnit. | Static path; emulated grid against single-trigger references. | Bit-exact; shape- or pitch-dependent leads fail. |
| A-H021 | confirmed (2026-12-17, loop cycle): one trigger path for pads, MIDI and steps; 44-sample hand-over at any pitch; note → pitch per stretch mode (A-F201–A-F204) | Every retrigger source gives the 44-sample close and the new voice at offset + 44; MIDI note n sets pitch + 100(n − 48) cents. | Source paths; hand-over grid; all 128 notes × pitches × modes. | Bit-exact; S-F059's rule fails outside OFF. |
| A-H022 | confirmed (2026-12-17, loop cycle): 16 tracks × one PlayerUnit, polyphony 1, no shared pool; a trigger during a close drops the pending voice (A-F205–A-F209) | Each sample track owns one voice built with the track; nothing caps or steals voices across tracks. | Constructor call sites; global search with a planted positive; 2–4 tracks in one emulator. | Each track equals its solo render; shared-pool plants fail. |

### Unit notes, 2026-12-16, round 3 (statuses unchanged)

Physical-unit results from the third unit session ([findings-ledger.md](findings-ledger.md#2026-12-16-physical-unit-round-3-cpu-per-mode-loop-reverse-envelope-gate-all-settings-restored)).
They inform the hypotheses below; none is closed, because each target asks for an emulated, bit-exact model.

- **A-H005:** one retriggered sample added ≈ 100 k cycles per block in OFF and RESMPL, two thirds of it on
  `AudioWorkerSC4`, and ≈ 85 k in M.TMP, about 85 % on the ALSA thread (A-F101). Per-thread counts include hand-off
  overhead, so "per-voice work runs on a worker thread in OFF/RESMPL" is `likely`; the code is not identified.
- **A-H007:** LOOP wraps at the sample end to LOOP START (0 or 64,406), period = the loop body's length, no level
  change seen (A-F102).
- **A-H008:** REVERSE plays from the sample end (START and LOOP START shown as the last frame); a 50-sample
  landmark offset is unexplained (A-F103).
- **A-H009:** at the default curve setting, attack and release are linear in amplitude and take the same time
  for the same value (32 → 0.30 s, 64 → ≈ 1.1 s, 96 → ≈ 2.25 s; 127 → ≈ 8 s extrapolated); hold measured only at 32
  (0.30 s); in GATE mode note-off starts the release (`likely`, A-F104, A-F105).
- **A-H010:** volume 50 → 25 is −12.0 dB, consistent with a square law; one ratio only (A-F106). Resolved 2026-12-17:
  track VOLUME is the mixer fader, (i/100)² from 10 to 100, not the velocity law (A-H018, A-F086).
- **A-H015:** the S-F047 double step 0 (S-F063; lateness matches, copy position does not) and the PEQ start-up
  dip (F226, `likely`) were measured on the unit.
- **A-H017:** not tested: CC 0 = 1 did not move the SCENE display with the transport stopped (A-F107,
  inconclusive).

### Unit notes, 2026-12-16, round 4 (statuses unchanged)

Physical-unit results from the fourth unit session ([findings-ledger.md](findings-ledger.md#2026-12-16-physical-unit-round-4-lfo-scene-switch-hold-all-settings-restored)).
As in round 3, none closes a hypothesis.

- **A-H009:** hold does not start after the attack; read with A-F104's one take, hold 64 ≈ 1.1 s like
  attack/release 64, so one time table for all three stages is `likely` (A-F112).
- **A-H010:** not tested further: the LFO depth analysis assumes A-F106's square law, so it cannot support it
  (A-F109).
- **A-H012:** on volume, SPEED is a period (T ≈ ((SPEED + 1)/32)² s from 24 up, 16 Hz at 0), DEPTH swings ±2 × DEPTH
  volume steps at volume 32, Trigger mode starts at phase 0, and the seven shapes are measured (A-F108–A-F110). Still to do:
  `speedRemap` itself, sync, the free-running mode, phase offset, other destinations and the update rate.
- **A-H017:** with the transport stopped a looped voice was cut abruptly around a scene switch, so a crossfade
  could not be seen (A-F111, `guess`; one take's timing does not match). The playing-transport case is still open.

### Unit notes, 2026-12-16, round 5 (statuses unchanged)

Physical-unit results from the fifth unit session ([findings-ledger.md](findings-ledger.md#2026-12-16-physical-unit-round-5-scene-switch-while-playing-lfo-sync-modes-and-destinations-all-settings-restored)).
None closes a hypothesis. The LFO results are gathered on [docs/sample-player/lfo.md](../../docs/sample-player/lfo.md).

- **A-H008:** REVERSE on a trimmed sample mirrors START and LOOP START on screen (START + LENGTH); the one reversed
  take on that sample was nearly silent (≈ −62 dBFS blips), cause open (A-F119). A-F103's 50-sample offset was not re-tested.
- **A-H012:** with SYNC on, SPEED is a length in 16ths at the project tempo, and a synced LFO in Trigger mode still
  starts at the note (A-F114). Mode is Trigger, Free or Sample & Hold; Free runs on through notes, Sample & Hold
  holds one value per note; Trigger restarted 0.15 s before the second note's onset in one take, not explained
  (A-F115). On volume the swing is a fixed ±2 × DEPTH steps at volumes 16, 32 and 48 (A-F116); on pan ±DEPTH steps
  (A-F117); on pitch ±DEPTH × 3/8 semitone (A-F118). Still to do: `speedRemap`, the full SYNC list, phase offset,
  Trigger On, the other destinations and the update rate.
- **A-H015:** the double step 0's early copy, measured with a sharp-onset sample, sits where S-F047 puts it and is
  absent at o ≈ 19–23 (S-F065). The PEQ dip recurred on a second slot (F227).
- **A-H017:** with the transport running a MIDI-started looped voice is cut about 33–42 ms after the switch is sent,
  with no fade (A-F113); a sequenced voice restarts with the new scene's volume from its first hit (S-F066). The
  0.44 s early cut of A-F111 did not recur in four takes.

### Unit notes, 2026-12-16, round 6 (statuses unchanged)

Physical-unit results from the sixth unit session, after a power cycle, with both outputs recorded
([findings-ledger.md](findings-ledger.md#2026-12-16-physical-unit-round-6-pan-on-both-outputs-reverse-retests-trigger-restart-sync-list-all-settings-restored)).
None closes a hypothesis.

- **A-H008:** on an untrimmed, non-periodic sample, reverse reads the reversed region to within 0.1 sample; A-F103's
  50-sample offset was most likely an analysis artefact (A-F121; 6,144 frames measured). A-F119's near-silent reverse was the short amp envelope ending
  the voice before the reversed decay gets loud (A-F122). Moving START while reversed drags LOOP START along.
- **A-H009:** note velocity 100 and 40 gave the same level on track 9 (VELOCITY 127), so velocity scaling was not
  seen there (A-F126). Round 7 settled it: the VELOCITY setting sets the level (127 → −10.66, 64 → −17.56,
  1 → −60.6 dBFS, 0 → silent), and note velocity does not (S-F071).
- **A-H012:** PAN is a balance law on both outputs and the LFO swings it ±DEPTH steps (A-F120); Trigger restarts at
  each note's sound (A-F123, 27 notes; A-F115's 0.15 s lead did not recur); the SYNC list has exactly 12 entries,
  ⌊CC × 12/128⌋ (A-F124); on volume the LFO clamps at 127 (A-F125). Round 7 (A-F140–A-F145):
  - VELOCITY has no effect.
  - LENGTH moves about 19 frames per DEPTH step.
  - LOOP START shortens the loop in both half-cycles.
  - START is sampled at note-on (no effect in Trigger mode with SINE, phase 0).
  - HOLD shows no effect.
  - PHASE OFFSET runs 0–99.

  Still to do: `speedRemap`, what phase offset does, Trigger On, the remaining destinations and the update
  rate.

- **A-H015:** the PEQ first-switch-on dip on a sustained signal on four
  fresh slots is comparable in size and length to F153's emulated dip (F228; not compared on the same windows).

### Unit notes, 2026-12-16, round 8 (statuses unchanged)

Ledger: [physical unit, round 8](findings-ledger.md#2026-12-16-physical-unit-round-8-lfo-envelope-send-fx-and-midi-destinations-phase-offset-trigger-on-all-settings-restored).
None closes a hypothesis.

- **A-H012:** the `LfoProcessor` code was traced (A-F153). It gives the speed law (period = 62.5 + 15,937.5 ·
  (SPEED/127)² ms, matching A-F108 to within 0.1 %), the DEPTH amplitude (round(100·d/63)/100) and one value per 64-frame block, and
  it explains the envelope, mixer, FX and MIDI destinations. On the unit:
  - VELOCITY, ATTACK, HOLD and RELEASE all work, about 2 steps per DEPTH step, fixed at note start (A-F147–A-F150).
  - Round 7's HOLD take actually ran on ATTACK (A-F146).
  - SEND AMOUNT ±round(127·A) per block (A-F151); an FX parameter gets + A × its range per block (F230).
  - PHASE OFFSET sets the start phase (A-F152); Trigger On selects the FULL or FULL + HALF steps (`static`; no
    difference seen on the unit, which makes no HALF steps, S-F073).
  - A MIDI track's LFO on MIDI CC1 PARAMETER 3 sends that CC (S-F072; the other MIDI destinations by code only).

  Still to do for the success test: a bit-exact model of the waveforms (in emulation), the LENGTH and START scales,
  FX scales beyond the compressor gain, and Free mode's start point.

### Unit notes, 2026-12-16, round 9 (statuses unchanged)

Ledger: [physical unit, round 9](findings-ledger.md#2026-12-16-physical-unit-round-9-lfo-length-and-start-scales-free-mode-start-sample--hold-all-settings-restored).
None closes a hypothesis.

- **A-H012:**
  - LENGTH: A × the loop body on the negative half with LOOP ON (A-F154).
  - START: A × (sample length − START), whole window, read at note start (A-F155).
  - LOOP START and PITCH from the code (A-F156).
  - The phase restarts when the transport starts; S&H samples the running LFO (A-F157).
  - PITCH BEND and AFTER TOUCH need ACTIVE (S-F074).
  - Compressor gain in whole dB (F231); FX conversions from the code (F232).

  Still to do: a bit-exact model of the waveforms (in emulation), and the FX scales on the unit beyond the compressor
  gain.

### Unit notes, 2026-12-16, round 10 (statuses unchanged)

Ledger: [physical unit, round 10](findings-ledger.md#2026-12-16-physical-unit-round-10-lfo-length-positive-half-phase-reset-at-play-all-settings-restored).
None closes a hypothesis.

- **A-H012:** LENGTH's positive half moves the loop end by A × (sample end − end) (A-F158). The code path of the
  phase reset is known: transport start, or bar 1 after a COUNT IN (A-F159). On the FX side, Delay TIME and Lo-Fi
  PREAMP match the code (F234), and the compressor follows its stepped gain over long notes (F233). Trigger On with
  HALF steps is not testable on 1.60.

  Still to do: a bit-exact model of the waveforms (in emulation), the modulation effects on the unit, and incoming
  MIDI Start / Continue.

### Unit notes, 2026-12-17, round 11 (statuses unchanged)

Ledger: [physical unit, round 11](findings-ledger.md#2026-12-17-physical-unit-round-11-track-volume-and-velocity-laws-all-settings-restored).

- **A-H010:** both gain laws are measured on the unit. VOLUME (CC 7) follows the mixer table at `0x83e050` to within
  0.05 dB from 127 down to 1, and 0 is silent (A-F170; it replaces A-F106's "square law" `guess`: the table is
  (i/100)² only from 10 to 100). VELOCITY (CC 26) follows the Amplifier volume law `0x3492f8` (A-F171). The
  emulator's −9.5 dB for 50 → 25 was the VELOCITY law, not a disagreement. Still to do for the hypothesis: the
  interaction with the lock-4 volume (S-H039).
- **A-H012:** six insert effects match their models on the unit (F240–F246; Distortion DYNAMICS rough, F242 open), and incoming Start /
  Continue under INTERNAL sync did nothing visible (S-F080). Round 12: F242 is after the track fader (F247), DYNAMICS,
  Flanger FEEDBACK and fast Phaser rates match (F248–F250), Start plus clock under INTERNAL did nothing (S-F081),
  pause/resume keeps the LFO phase (A-F173), and VELOCITY applies at note start (A-F172).

## Out of this milestone (next milestones, listed for the coverage map)

Live sampling and recording (`LiveSampling`, `OnMemoryRecorder`, `RecMonitorUnit`), audio
input / THRU / input gain (H054, H059), resampling and bounce (`AudioRenderer`,
`AudioRenderingManager`, renderer mode H061), metronome (`MetroPlayer`), sample preview
(`SimplePlayer`), meters (`GeneralLevelMeter`, `IClipMeter`, `PeakDetectorUnit`), the ALSA
float → S16 copy stage and 16-channel output map (H015), analog filter control
(`DaveSmithManager`, H093/H094), and engine load and latency measurement.

## Estimate

About 15–20 research cycles. The effects loop measured 25–90 minutes per cycle, so roughly
3–5 days of run time. A-H001, A-H002, A-H006–A-H010 are routine (one or two cycles each).
A-H003/A-H004 (Scan and FGPR) are the bulk and the main risk: if one of them is a
multithreaded or table-heavy design, bit-exact may take several cycles or fall back to a
tolerance match. A-H015 needs the owner once, to cable the outputs; after that the runs are
hands-off.
