# Open questions and next steps

Where the research stopped, and the smallest useful next step for each thread.
Nothing here is an instruction to act on a physical device; see
[DISCLAIMER.md](../DISCLAIMER.md).

## For a successor picking this up

The highest-value, lowest-risk continuations that need **no hardware**:

1. **Finish the cross-version function diff.** The 1.30→1.31 pilot (two reader
   candidates) is the seed. Extend it to a real version-to-version diff of
   `EP085_Main_R` using the Ghidra scripts in `tools/firmware/ghidra/` and your
   own extracted binaries. Bind every finding to a version + address.
2. **Run a rebuilt package through Gates B and C yourself.** The updater's
   acceptance chain is now mapped and a builder is published
   ([upd-agent-guide](upd-agent-guide/README.md), [tools/upd/](../tools/upd/README.md)).
   What a successor cannot yet do from this repository is the original-installer
   run (Gate B) and the boot of the written bytes (Gate C): porting those
   harnesses is the next software-only step. No hardware is involved.
3. **Compare shipped kernels against the GPL source.** Confirm whether the held
   initramfs/config actually reproduces each release's `uImage`. This underpins
   any boot/recovery claim. **Half done (2026-12-16):** on one 1.60 unit the running
   configuration equals the GPL `.config`, and both kernel banks equal the official 1.60
   uImage ([system-survey.md](system-survey.md#kernel)); the byte-for-byte rebuild is still open.
4. **Push the board emulator further.** [`emulation/board/`](../emulation/board/)
   reproduces boot to application launch. The next questions are concrete:
   supply a fake AK4458 device or ALSA null configuration to see whether the
   SIGSEGV goes away, and model enough of the missing MTD/NAND to get past the
   recovery check. This is all software; no hardware is involved.
5. **Finish the effects around the DSP.** Every live 1.60 effect and the whole mixer
   are reconstructed, with a repeatable recipe
   ([effects/README.md](effects/README.md#continuing-the-work)). What is left is how the
   sequencer and the UI drive them: LFO modulation, per-step FX locks and the FX popup
   contents come first; see [Effects](#effects). Needs your own 1.60 binary and a
   single-function emulator, no hardware.
6. **If you have a unit: drive and watch it hands-off.** With [netdbg](upd-agent-guide/NETDBG.md), a
   computer can now see the screen ([screen-capture.md](screen-capture.md)), read the LED frame and press
   any control or tap the touchscreen ([input-injection.md](input-injection.md)), all in RAM and reverted
   automatically. Many "unit check" items below (FX labels, UI step sizes, which page shows what) become a
   scripted session with nobody at the unit:
   [NETDBG.md → Driving a unit hands-off](upd-agent-guide/NETDBG.md#driving-a-unit-hands-off).
7. **Improve the symbol set.** `symbols/` covers 1.60 startup + Mixer/Send. Label
   more of the audio/MIDI/UI graph; correct inferred names/types as you verify
   them. Keep `symbols/labels-1.60.json` as the source of truth.

## Thread-by-thread open questions

| Thread | Open question | Status |
|---|---|---|
| Decoder key | Does the one key work beyond 1.50/1.60, and across hardware revisions? | Unknown. Same key decoded all six held releases; universality not shown. |
| Updater | Which checks govern update acceptance? | **Answered (static + emulated):** a 4-byte marker and a CRC32 of the ciphertext, then decryption to a mountable ISO; no cryptographic authentication. See [upd-agent-guide/FORMAT.md](upd-agent-guide/FORMAT.md). Open: the panel-MCU code behind the vendor's MODE + HOLD entry. |
| Repack | Can an image be repacked into an accepted update? | **Yes in emulation** (original checker and installer, 1.60): deterministic builder in [tools/upd/](../tools/upd/README.md). **No physical installation recorded.** See [HARDWARE-TESTING.md](upd-agent-guide/HARDWARE-TESTING.md). |
| Boot/recovery | Does A/B kernel selection give usable rollback? | Static answer: the updater writes the inactive bank and switches only after success; U-Boot has **no automatic fallback**. **On one 1.60 unit (2026-12-16):** `kernel_bank=A`, both banks hold the identical official 1.60 kernel, and the live environment has no fallback logic and `bootdelay=0` ([system-survey.md](system-survey.md#boot-u-boot-environment-and-kernel-banks)). Physical recovery routes unproven. See [RECOVERY.md](upd-agent-guide/RECOVERY.md). |
| Components | What exactly does each package image update? | Write map for the USB path established statically and in emulation ([VALIDATION.md](upd-agent-guide/VALIDATION.md#gate-b-write-model)); panel-MCU effects of the mode commands still unknown. |
| Panel MCUs | Protocol/role of `PANELCOM1/2.mot`? | **Answered (static + emulated app):** both directions mapped field by field. The input record covers 37 named buttons, the pads, volumes, touch and encoders. The output frame covers 32 RGB and 35 single LEDs. PANELCOM2's scan/report code and PANELCOM1's relay and LED unpack are traced, and the update-mode latch on byte 0 ≥ `0xF0` is documented. See [control-panel/](control-panel/README.md). Input side checked on one unit ([real-unit.md](control-panel/real-unit.md)). Open: physical LED per index, MCU emulation, stub-free PLAY/STEP; see [Control panel](#control-panel). |
| Subsystems | How do audio/MIDI/UI/panel communicate and meet timing? | **Partly answered on one unit (2026-12-16):** core 1 runs the ALSA callback (~35 % at idle), cores 2–3 the two audio workers and inputs, core 0 everything else (UI, panel I/O, timers, network, USB, IRQs); FIFO/RR 99 on a PREEMPT (not RT) kernel, HZ 1000; all five PCM streams 44.1 kHz, 64-frame periods, 2 periods ([system-survey.md](system-survey.md#the-application-at-run-time-threads-cores-priorities)). The message passing between them is not traced. **2026-12-16, static:** the five fixed ALSA devices, the linked start, the copy to the three DACs, the input path, the UI stack, USB/MIDI device handling and power are mapped in [subsystems/](subsystems/README.md). |
| Normalize | Legal all-owner sample reload in firmware (producer/lifetime protocol)? | Blocked; empty roster observed; host tool works, integration does not. |
| Startup | How much parent-init work remains before a natural drawable display? | Partial in emulator; no persistent causal wait established. |
| Effects | LFO → FX modulation, per-step FX locks; a few edge behaviours on the device. (Which FX the popup offers: answered on a unit, F214.) | DSP done: every live effect, the wrapper, the processors, mixer, buses, output stage and headphones reconstructed (emulator-validated). Open items in [Effects](#effects). |
| Sequencer | What a parameter lock does to the following unlocked steps; retrigger and realtime input, mute/solo, MIDI note output, MIDI clock/transport and MIDI input. | Clock, step timing, swing, nudge, tempo (internal sync), step records and locks, trigger types, patterns/scenes and voice triggering reconstructed (emulator-validated). Open items in [Sequencer](#sequencer). |
| Storage | Whether real units pass the first-boot format check; on-unit resume behaviour (P3–P6). Parked: `resumeProject` caller, `ProjectManager` ops +0x58/+0x60 and check `0x3391a0`, ten listing callers, the `.wav.dat` append case. | **Answered on one 1.60 unit (2026-12-16):** the live NAND environment (single copy, read over SSH, no serial console needed), the eMMC boot areas (empty, read-only), P2 (no `resuming` at rest) holds, and P7 is refuted: that unit's eMMC carries a Windows-style FAT32 format, not the unit's own ([system-survey.md](system-survey.md#storage-nand-and-emmc)). The rest is open; static/emulated picture in [storage.md](storage.md). |

## Effects

Where the 1.60 effects work stopped. Every live effect, the shared `EffectBase` wrapper,
the FX processors and the whole mixer and output path are reconstructed, with
bit-exact models (status table in [effects/README.md](effects/README.md#status)). What
is left is mostly **around** the DSP: how the sequencer and the UI drive it. The evidence
is in the [findings ledger](../research-notes/F-effects/findings-ledger.md); every `H0xx` ID
below is defined, with its status, history and settling test, in the
[hypothesis table](../research-notes/F-effects/hypotheses.md).

Each item below is an open hypothesis with its ID, its current label, and the test that
would settle it. All addresses are 1.60 unless marked **[1.50]**. "Emulator" means the
single-function method in
[effects/README.md](effects/README.md#how-the-effects-were-validated): it needs your own
1.60 `EP085_Main_R`, `libm.so.6` and `libgcc_s.so.1`. "Static" means a disassembler is
enough. The reference scripts in [tools/fx/verify/](../tools/fx/verify/README.md) show how
each earlier question was tested.

### What a reimplementer would miss first

These were put aside when the research was frozen at "reconstruct the 1.60 FX DSP
algorithms". An independent review named them as the gaps that matter most for a
faithful instrument. Most useful first.

1. **H068 — LFO → FX parameter modulation** (*likely*). Each track's LFO can target an
   effect parameter. The parameter manager has a destination field (`+0x5c`, written by
   manager slot 13), and destination ids 100–155 address FX1 and 200–255 address FX2
   through the manager's slot-57/58 tables (F135). How the LFO value is turned into a
   change of the effect parameter (added to the knob value? scaled? per block?) was not
   traced. **Update (2026-12-16, unit round 8):** traced (`static`) and consistent with one unit take (F230,
   `likely`). Manager slot 13 stores the id and the LFO's value (A × the wave); slot 10 applies clamp01(stored +
   value) every block. On the unit, the compressor's OUTPUT GAIN rose 3.0 / 6.0 / 12.0 / 18.5 dB at DEPTH +4 / +8 /
   +16 / +24 and followed the LFO during a note (F230, A-F153). **Update (round 9):** the gain is whole dB,
   round(50·x) with the product in double, which explains the +8 / +16 shortfalls (F231, re-measured at low level up to DEPTH +40), and
   every insert effect's LFO conversion is read from the code (F232; Ducker not traced). Round 10: long notes follow
   the stepped gain pass by pass, so round 9's late-note drop is withdrawn (F233). Delay TIME follows its knob law 10 + 990·x ms (about 1 % short at large A),
   and Lo-Fi PREAMP follows the code's small-signal (1 + 0.2·10^(42x/20))/1.2 (F234). **Next test:** measure the modulation
   effects with a measure other than level and delay.
2. **H003 / H070 — Per-step FX parameter locks** (out of scope; a lead is *likely*). The
   sequencer can store an FX parameter value per step. In **[1.50]** the lock machinery
   is known (table `0x8a8fa0`, writers `0x34f314` / `0x34f3f0`, reader `0x350d98`; R002,
   R003). In 1.60, `0x351c70` / `0x3535dc` have the same 49-case set and read step words
   through the int8 table `0x8ab198`, which equals the manager's sub-slot table on all 55
   valid rows (F159). Whether the second FX unit in the step data drives FX2 locks is a
   *guess* (H070). **Next test (static):** confirm that `0x351c70` / `0x3535dc` are the
   1.60 counterparts of the [1.50] reader (addresses-only masked match), then follow the
   value they read to the parameter manager (slot 6, `vt+0x18`) and check the unit-1 path
   against FX2.
3. **H066 / H019 — Which effects the FX popup offers, under which names and in which
   order** (deferred). **Answered on a physical unit (2026-12-16): F214.** Insert: NONE, CHORUS,
   FLANGER, 2 BAND EQ, FILTER, DELAY, LO-FI, COMPRESSOR, DISTORTION, PHASER, DUCKER. Send and Master
   (identical): NONE, DELAY, REVERB, CHORUS, FLANGER, 2 BAND EQ, FILTER, LO-FI, COMPRESSOR,
   DISTORTION, PHASER. The eight items without a class never appear. Each type's knob page, labels,
   ranges and steps were then read too (F216–F221, [parameters.md](effects/parameters.md#measured-on-a-unit)).
   Left open: which handler serves each Insert cell (static). The original text follows. The popup's string list has 20 items, eight of them with no DSP
   class: Ring mod, Tremolo, Auto pan, Auto wah, Limiter, Vinyl brake, Trans, Roll (F131).
   **Already answered (F171):** the popup's handlers map to Off, Chorus, Flanger, Phaser,
   Distortion, LoFi, Delay, Reverb (Send/Master only), 2-band EQ, Filter, Compressor and
   Ducker; the other handlers call no type setter, so those items cannot select an
   effect. Which handler belongs to which visible item is *likely* only (by list order).
   **Still open:** whether the eight items without a class are shown at all, per context
   (Insert / Master / Send), and the exact on-screen labels and order. **Next test
   (static):** decompile the item-enable and item → effect-ID code in `0x3bec88` and
   `0x3c237c` (`FxSelectPopupWidgetController`) for each context, and tie each handler to
   its list row.
4. **H053 — Denormal parity through the real output selectors** (*likely*). The
   track-mix model is bit-exact on normal audio, but with denormal input 24,797 samples
   differ when the real `OutputSelector` code runs (F101). The device runs with
   flush-to-zero off (F202–F205), so denormals do occur. This matters only for bit-exact
   tails, not audibly. **Next test (emulator):** use the real `0xe6b8c` in the track-mix
   comparison instead of stand-ins, add its four ×1.0 NEON copy passes (which flush
   denormals) to `track_mix.py`, and re-run denormal and noise input in routing modes
   0, 1 and 2.
5. **H032 — Phaser retrigger on sequencer start** (*guess*). The Phaser restarts its
   oscillator at the peak when slot 10 is called (modelled, F046). Who calls it on the
   device (sequencer start, pattern restart?) is not known. **Next test (static):** find
   the callers of `EffectBase` slot 10 (virtual call `[vt+0x28]` on effect objects) from
   the processors, the parameter managers and the sequencer transport listeners.
6. **H045 — Insert Delay warm-up silence** (*guess*). After start-up or a reset, an echo
   source in the first D samples is muted and never re-enters through the feedback
   (modelled, F079; see [insert-delay.md](effects/insert-delay.md)). Whether this is
   audible depends on when the device activates or resets the effect. **Next test
   (static):** list the callers of slots 5 and 27 on the device (pattern start, FX type
   change, project load) from the processor and manager code.
7. **H088 / H090 — Can the compressor's look-ahead be switched on?** (*guess* /
   *likely*). The Insert compressor's LookAhead (slot-14 index 6) has no UI writer and
   the Insert reload sends no index 6 (F166, F169), so it is *likely* always off. On
   Send/Master, a SYNC byte left over from a time effect can become LookAhead at the next
   reload (F167). Which code calls that reload (manager slot 51, not in the UI interface)
   is open. **Next test (static):** list the virtual calls at primary-vtable `+0xcc` on
   manager objects (`TrackUnit +0xe8[i]`, `MasterFxUnit +0x80`, `SendFxUnit +0x88`) and
   their callers; for H090, trace the project-load property binders (H087) for byte
   `+0x28` of an Insert compressor's `prj::EffectData`.
8. **H093 / H094 — Is the analog-filter loop reachable at run time?** (*likely*). The
   digital side of the analog-filter send/return loop is modelled (F187–F191, see
   [signal-flow.md](effects/signal-flow.md#analog-filter-loop)). Whether the filter on/off
   setters (`IDaveSmithManager` slots 3/4) are called from the panel, and whether the
   return gate (`AudioDeviceInputUnit` slot 45 `0x1ad4e4`) opens when the loop is active,
   is open. **Next test (static, then emulator):** sweep `.text` for virtual calls at
   `vt+0xc` / `vt+0x10` on `IDaveSmithManager` objects and decode `GpioCallback`
   `0xc4324`; find the `vt+0xb4` caller and emulate `0x1ad4e4` for its four argument
   combinations.
9. **H015 — The copy stage from graph channels to the three DACs** (out of scope). After
   each callback, the ALSA thread copies graph output channels into the buffers of
   `hw:ak4458audio,0` and `hw:ak4452audio,0/1`. Needed only for a complete
   input/output map. **Next test (static):** decode the `(source channel, destination
   channel, n)` arguments of the copy calls (`0x577d5c`) at each call site in
   `0x58e4c0–0x58e718`, and tie the device loop index in `open` (`0x590320`) to the PCM
   names.
   **Answered statically (2026-12-16):** the full graph-to-DAC map is in
   [subsystems/audio-io.md](subsystems/audio-io.md#the-copy-stage-ss-f04-ss-f05-answers-effects-h015) (SS-F04): the
   master pair lands on AK4458 slots 6/7, pairs 2/3, 4/5, 6/7 on slots 4/5, 2/3, 0/1, headphones and the filter send
   on the two AK4452 interfaces, and the resample pair 12/13 on no DAC. Static only.

### Other open edges of the effects and mixer

- **H036 — Fresh heap on the device** (*guess*). A few routines read object memory their
  constructor never writes (oscillator counters, F051; Flanger, F066). The models assume
  zero. **Next test (static):** identify the allocator used for the effect kernels and
  whether it returns zeroed memory.
- **H030 — PEQ start-up dip** (*guess*, partly answered). The activation fade reduces
  the first-block quirk of the 2-band EQ to a −3.7 dB, ≈3 ms dip at the first activation
  only (F153); band type 5 is unreachable from the UI (F171). **Next test (emulator):**
  none needed for the DSP; whether the dip is audible needs a unit. **Unit audio check (2026-12-16, F225):**
  switching a default 2 BAND EQ on during a sound gave no dip above about 0.5 dB, the first time or the second.
  Inconclusive, because the instant of activation was not observed. A cleaner test would switch the EQ on during a
  sustained tone, and would also record when it switched. **Unit (2026-12-16,
  F226, F227, F228, `likely`):** a one-time dip at a slot's first switch-on, none at the second.
  On a sustained signal after a power cycle (F228; it supersedes F226/F227's depths, taken on
  decaying hits) four fresh slots dipped to 0.68–0.83 (32-sample RMS) for 64–160 samples,
  comparable in size and length to F153's emulation. Still open: a like-for-like comparison with
  F153 on the same windows, why track 9 FX2's dip was shallower, and audibility. Since the last
  power cycle, track 9 and track 1 FX1/FX2 are used up.
- **Unit comparisons, round 11 (2026-12-17, F240–F246; no hypothesis ID).** Six insert effects agree with their
  models by magnitude response and delay trace. Open from that round:
  - **F242:** a voice at VELOCITY 40 or above, boosted about +20 dB by an insert saturates somewhere between the voice and the
    outputs. (Round 11's next test, stepping VELOCITY under a held note, cannot work: VELOCITY is taken at note start, A-F172.)
    **Round 12 (F247, `likely`):** after the track fader, at a fixed output ceiling; lowering VOLUME removes it. Open:
    mix bus or output stage, and the MASTER knob (front panel, not tested). **Round 14 (F253, `likely`):** before the
    MASTER knob, which only scales the clipped signal. Open: digital clamp or the analog section's DRIVE (not moved).
  - **F243:** Distortion DYNAMICS matched in level but not in detail (1–1.6 dB band rms). **Round 12:** matches
    within 0.10–0.55 dB band rms (F248, `likely`).
  - **F245:** Flanger FEEDBACK was not tested. **Round 12 (F249):** levels match from 0 to 100 at zero delay (WIDTH 0); the
    swept comb and FEEDBACK 127 (model 1.1 dB louder) are open. **Round 13 (F251):** the swept comb matches from 0 to 100
    (0.11–0.42 dB band rms); FEEDBACK 127 (2.35 dB) is still open.
  - **F246:** Phaser RATE above the slowest steps was not resolved on the snare loop; a steady noise or tone
    sample would allow it. **Round 12 (F250):** CC 24, 48 and 96 resolved by a phase-free method and match; CC 6 weakly.
    **Round 13 (F252):** CC 6 resolved over six cycles (0.18 dB band rms; CC 4, 5, 7 and 8 about 7 dB).
- **H073 — Are the effects ever rebuilt?** (*likely* no). Effects are built once at
  application start (F141). **Next test (static):** census of calls to the graph build
  (`0x1bc8d4` via `+0xdc`, `0x1b6284`, `0x5712cc`) from project load and audio-device
  restart.
- **H085 / H087 — What a new or loaded project sets** (*likely* / *guess*). A new
  project *likely* starts every FX slot "Off" (F165). Which fields a saved project
  restores is a *guess*. **Next test (static, then emulator):** trace `ProjectManager`
  slot 4 `0x33dd78` and the `ProjectData` constructor `0x339448` for any default-project
  load; decode the six `prj::EffectData` property binders (vtables `0x8ae640…0x8ae708`).
- **H091 — The 17th "dummy" `EffectData`** (*guess*). A scene can be redirected to a
  dummy record (`0x186cc8`), so bypass and type would come from it while redirected.
  **Next test (static):** find the `vt+8` calls on `SceneSwitchable<EffectData>` objects.
- **H092 — SHIFT and encoder steps** (confirmed in part). **Shown on a physical unit for PITCH, VOLUME
  and PAN (2026-12-16): F215** — SHIFT + one detent stepped PITCH by 0.1 (plain: 1.0) and VOLUME/PAN
  by 1 either way. **Later the same day (F218, F219):** SHIFT + one detent moves one index on every
  effect knob, including the free-mode Insert Delay time (470 → 471 ms); but records carrying two or
  more detents within about 30 ms of the previous record are multiplied (×2 … ×6), so there is an
  encoder acceleration for fast turns. Open: where that multiplier is applied. One detent with SHIFT
  gives the fine step (F185). **Next test (emulator):** feed a synthetic panel record for SHIFT and a
  detent to `0x55767c` and trace the delta into `0x2c004c`.
- **H096–H099 — Ducker trigger edge cases** (*guess* / *likely*). The trigger rule is
  reconstructed (F192–F201, [ducker.md](effects/ducker.md)). Open: the realtime-hit
  dedupe while recording (H096), which thread pad and MIDI hits arrive on (H097), whether
  any audio-thread node erases a realtime dispatch unseen (H098), and whether SOURCE = 16
  is reachable (H099). **Next tests (static):** callers of the `triggerSound` entry
  points and their threads; owners of the `setRealTimeSequenceData` vtable words;
  classification of the remaining slot-14 call sites with index 10.
- **H060 — Volume sample offsets across blocks** (*guess*). If any writer mixes the
  offset and plain setters on one volume object, the mixer models must keep the offset
  across blocks (F110). **Next test (static):** list slot-2/slot-3 calls on fader, pan
  and send objects.
- **H104–H106 — Headphone sources** (*guess* / *likely*). What the headphone input pair
  2/3 carries in normal use (H104), what the three monitor pairs are (H105), and whether
  the audio input's left channel leaks into a cue pair through a graph fan-in (H106).
  **Next tests:** trace the writer of `DeviceInputUnit +0xa0`; decompile
  `RecMonitorUnit` `0x1ac134`; decode the JUCE graph's fan-in handling for that node.
- **H095 — Line-input polarity** (*likely* inverted). **Next test (emulator):** DC per
  channel through `0x1ad590`. **Answered statically (2026-12-16):** the `PhaseInverter` on the line input multiplies
  both channels by −1.0 unconditionally and is always created (SS-F08,
  [subsystems/audio-io.md](subsystems/audio-io.md#the-input-path)); the emulator test would upgrade it.
- **H078, H100 — Sample-rate change while running** (*guess* / *likely*). `EffectBase`
  slot 3 `0x105f2c`: does it leave the wrapper as a fresh activation would (H078), and
  does it overwrite a saved register for the 11-parameter Ducker (H100)? **Next test
  (emulator):** run slot 3 from 44.1 to 48 kHz mid-run on a stub and on a Ducker.
- **H103 — A further `IirFilter2` subclass** (*guess*). `0xe2680` is *likely* the
  coefficient routine of a filter no modelled effect uses. **Next test (static):** resolve
  the vtable that holds `0x83bcb4` via RTTI.
- **H084 — Reload and lock races** (*guess*). **Next test (emulator):** the Insert
  manager reload with `+0x30 ≠ 0`; the FxParamIndex values the callers of manager slot 6
  can pass.

### Model and harness housekeeping

Small, known improvements; none changes a documented result.

- **H048:** IEEE division for the compressor's out-of-range ratio index 0 (removes the
  only known model crash).
- **H067:** saturating conversion for infinite or NaN input in the LoFi and
  Performance-FX LoFi crushers.
- **H102:** full-range argument reduction in `fdlibm_tanf.py` (the Phaser model fails at
  22.05 kHz; the device runs 44.1 kHz).
- **H081:** the Insert Ducker feed in the full Insert processor model.
- **H071:** confirm that the disabled inserts on MIDI tracks cost no DSP work.
- **H072, H101:** harden two static verifiers (`H006_fx2_routing.py`,
  `H038_fpscr_census.py`).
- **H024:** list every owner of the shared LoFi building blocks (partly done: F037,
  F040, F047).

### Outside the DSP scope

- **H008:** the analog filter is analog hardware, controlled, not computed.
- **H016, H017:** that one ALSA period is one 64-frame callback; that the codec drivers
  only move PCM. Low priority. **H016's period size is confirmed on a unit (2026-12-16):** all five
  streams run 64-frame periods at 44.1 kHz ([system-survey.md](system-survey.md#audio-devices)).
- **H054, H059:** the audio-input / THRU path and the input gain. **Advanced statically (2026-12-16):** the `MultiTrackUnit`'s
  (MTU, the per-track mixer's) own input units are a `RecMonitorUnit` (+0xf4) and an `AutoBpmDetector` (+0xf8), and the ×2 input gain applies to
  the analog filter return, not the line input, which goes through a `PhaseInverter` (H095)
  ([subsystems/audio-io.md](subsystems/audio-io.md#the-input-path), SS-F08, SS-F09).
- **H058:** which panel pot drives `OutputVolumeController` (F113).
- **H061:** the renderer-mode state machine around the bulk mute (F112).
- **H069:** what the "master tempo" quality switch changes (F137).

### Answered since the first version of this list

One line per item; the page has the detail.

| ID | Question | Answered in |
|---|---|---|
| H033, H034 | Chorus, Flanger algorithms | [chorus.md](effects/chorus.md), [flanger.md](effects/flanger.md) (F057–F068) |
| H035 | Distortion | [distortion.md](effects/distortion.md) (F069–F074); H042 knob roles confirmed (F170) |
| H039, H043 | Insert Delay; Send/Master Delay | [insert-delay.md](effects/insert-delay.md), [send-delay.md](effects/send-delay.md) (F075–F080, F115–F120) |
| H005 | Reverb (refuted as "JUCE Freeverb"; an own design) | [send-reverb.md](effects/send-reverb.md) (F121–F127) |
| H040, H041 | Compressor; Ducker | [compressor.md](effects/compressor.md), [ducker.md](effects/ducker.md) (F081–F094) |
| H049, H050 | Ducker trigger senders and host rule | [ducker.md](effects/ducker.md) (F192–F201) |
| H064 | Performance FX | [lofi.md](effects/lofi.md#performance-fx-lofi-never-constructed): never constructed (F128–F130) |
| H011, H044, H074 | EffectBase interface, slot-18 wrapper, Insert compressor start delay | [effectbase.md](effects/effectbase.md) (F138–F149) |
| H022, H014, H018 | Activation fade, dry/wet law, post-stage high-pass | [effectbase.md](effects/effectbase.md) (F144–F149) |
| H025, H076 | Slot-27 resets | each effect page (F150) |
| H012, H037, H056, H077 | Type switching; Master and Send processors | [fx-processors.md](effects/fx-processors.md) (F154–F158) |
| H079, H080 | FX ON/OFF start mode (dormant); Insert bypass sources | [fx-processors.md](effects/fx-processors.md), [parameters.md](effects/parameters.md) (F176–F182) |
| H020, H027 | Send FX types; Master/Send multi-mode filter | [fx-processors.md](effects/fx-processors.md), [multimode-filter.md](effects/multimode-filter.md) (F173–F175) |
| H004, H083, H086, H082 | FxParamIndex → slot 14; enums and `prj::EffectData` defaults; UI reach; SYNC, step law | [parameters.md](effects/parameters.md) (F159–F172, F183–F186) |
| H009, H010, H055, H052, H057 | Track mixing; send bus and master; device output; analog-filter loop; headphones | [signal-flow.md](effects/signal-flow.md) (F095–F114, F187–F191, F209–F213) |
| H006 | FX2 on Sample/Thru tracks (refuted as stated: FX2 is insert slot 1 on every track type) | [effects/README.md](effects/README.md#how-effects-work-in-the-160-app-overview) (F132–F137) |
| H038, H029 | FPSCR flush-to-zero; host-libm independence | [numerics.md](effects/numerics.md) (F202–F208) |

## Sequencer

Where the 1.60 sequencer work stopped. The clock and transport, step timing, swing, nudge,
tempo (internal sync), step records and locks, trigger types, patterns, scenes and the
arrangement, and sample-track voice triggering are reconstructed, most with bit-exact
models (status table in [sequencer/README.md](sequencer/README.md#status)). The evidence is
in the [sequencer findings ledger](../research-notes/S-sequencer/findings-ledger.md).

Each item is an open hypothesis with its `S-H0xx` ID, as listed in
[sequencer/README.md → Open questions](sequencer/README.md#open-questions). The topic pages
name further side questions (S-H021 and up) where they arise; those were deferred as outside
the core scope. Testing any of them needs your own 1.60 `EP085_Main_R` and the
single-function emulator described in
[sequencer/README.md](sequencer/README.md#how-the-sequencer-was-validated); the reference
scripts in [tools/seq/verify/](../tools/seq/verify/README.md) show how the earlier questions
were tested.

### In progress

- **S-H012 — Parameter locks at trigger time.** **Answered on a physical unit (2026-12-16): S-F052, S-F053,
  [locks-and-midi-clock.md](sequencer/locks-and-midi-clock.md).** A step's locks are applied together with its
  trigger to the player, the track mixer unit, the LFO and the effects. The open part is what
  happens on the **next** steps of the track that carry no lock: does the parameter keep the
  locked value or return to the track setting, and by what rule for each receiver? See
  [voice-triggering.md](sequencer/voice-triggering.md) and
  [stepdata-and-locks.md](sequencer/stepdata-and-locks.md).

### Open

- **S-H013 — Retrigger and realtime input.** How the retrigger (roll) count and rate set the
  repeat times; how pad hits played live are timestamped, de-duplicated and, while recording,
  quantised onto steps.
- **S-H014 — Mute, solo and track types.** What mute and solo actually stop (the trigger, the
  effects trigger or only the output), and what MIDI and the other track types skip.
- **S-H015 — MIDI note output.** How note number, velocity, channel and note length of a MIDI track
  are derived, and when the note-off is sent. **Partly answered on a physical unit (2026-12-16): S-F057, S-F058**
  ([ledger](../research-notes/S-sequencer/findings-ledger.md), [midi-implementation.md](midi-implementation.md)).
  - A pad hit sends note 60 on the track's channel with a fixed velocity, and its note-off follows the pad release.
  - A sequenced step of LENGTH 1 or 2 lasts that many 16ths (except before a repeated note, S-H040).
  - Note-offs are sent as `9n nn 00`.
  - Panel STOP sends CC 123 on channels 1–14, then 2 and 1 (`likely` one per track), not on all 16; the FC can fall
    inside that run.
  - Still open: the velocity and note-number laws (velocity setting, note locks, transpose, harmony notes), and
    the half-step-early note-off before a repeated note (S-H040).
- **S-H016 — MIDI clock and transport.** **Answered for DIN MIDI on a physical unit (2026-12-16): S-F054–S-F056,
  [locks-and-midi-clock.md](sequencer/locks-and-midi-clock.md).** Whether the 24-ppqn tick of the play head is the MIDI
  clock output; how incoming clock (and Pro DJ Link) sets tempo and position; Start, Stop,
  Continue and Song Position. **Under INTERNAL sync (2026-12-17, S-F080, `likely`):** incoming FA/FB/FC/SPP with no
  clock had no visible effect. Open: whether the `[vtable + 0x164]` check refused them or FA armed and waited for
  clock (next test: FA then F8 under INTERNAL).
- **S-H017 — MIDI input to sound.** How incoming notes reach the pads and tracks, and how incoming CCs
  map to parameters. **Mostly answered on a physical unit and in the code (2026-12-16): S-F059, S-F060,
  S-F067–S-F071.**
  - Notes 0–15 triggered tracks 1–16 for the loaded, unmuted sample tracks tried (1–4, 9); MIDI tracks do not respond.
  - Pitched notes play track pitch + (note − 48), limited to ±24, `likely` only at and below +1 semitone: notes 60 and
    72 measured 0.75 and 1.0 semitone low. Notes outside 24–72 were ignored.
  - A note-off ends a GATE track (`9n nn 00` and `8n` alike).
  - CC 7 sets VOLUME one-to-one. CC 10 sets PAN as value − 64, with 127 → R64.
  - CC 32 value *v* selects pattern *v* + 1.
  - Program Change is ignored, stopped or playing (S-F068). SysEx is dropped without a reply (S-F067).
  - The scaling of every other receive CC except FX is measured (S-F069).
  - OneShot ignores note-off, and every note-on restarts the voice (S-F070).
  - The track's VELOCITY setting sets the level, and incoming velocity does not (S-F071).
  - The FX CCs drive the FX page's knob columns, scaled to each knob's range (F229, round 8).
  - Still open: the exact law for large upward pitch shifts, and the kernel's DIN THRU
    path for SysEx.
- **S-H039 — The sample voice outside the tested domain.** The voice laws in
  [voice-triggering.md](sequencer/voice-triggering.md#unknowns) were emulated only for pitch 0
  (Scratch engine), loop off, PPM mode 0, infinite hold, linear curves, no LFO or lock-4 volume,
  sample end never reached, no scene crossfade and stop mode 2 not run. **Partly answered since:**
  the pitch-ratio law and the TIME STRETCH OFF engine (how a sample is read and interpolated at any
  constant pitch, for a fresh voice) are reconstructed in [sample-player/README.md](sample-player/README.md)
  (A-F003, A-F005–A-F008, A-F011; emulated results reviewed by the worker/critic loop, 2026-12-16). Still open here: the
  other time-stretch engines (`stretchMode`) and what the master-tempo switch changes (H069 on the
  effects side); a voice that follows a voice at another pitch on the same track (the engine's state
  carries over and is modelled bit-exact, A-F015–A-F018, A-F035–A-F038, with the model in tools/player; a pitch
  change during a voice is dropped on the setter path, A-F036) and the per-voice pitch path; loops in RESMPL and
  M.TMP (OFF-mode start, end and loop are answered, A-F043–A-F047) and reverse (`bReverse`); PPM modes 1 and 2 (also S-H033); stop mode 2; the scene
  crossfade on the voice (PU `+0x1b4` / `+0x1bc`); and the envelope times and volume curves. The three envelope tables
  (attack, hold, release) are read from the binary at run time and only two addresses are given
  (`0x348898`, `0x3492f8`), so a reader without a 1.60 binary cannot reproduce them. S-H039 is
  defined in these pages, not in the research ledger. This is the part of the
  instrument most people hear.
- **S-H040 — The early note-off before a repeated note.** On a MIDI track, a one-step note followed on the next
  step by the same note ended after half a step (62.2–63.7 ms at 120 BPM; every such case over two sessions, S-F057).
  Is this a formatter rule (for example to leave a gap before re-sending the same note), or a note-length lock
  on that one step? **Next test:** program the same note on two adjacent steps of a new pattern with no locks and
  capture MIDI OUT.

### Deferred

- **S-H018 — Other writers of the play state and position.** No code outside the `Sequencer`
  writes its play state (+0x23c) or free-running position (+0x268) as far as the scans can
  see; a typed whole-binary analysis would settle it.
- **S-H019 — Unresolved collaborators of the `Sequencer`.** The roles of the last constructor
  argument and of the fields +0x1cc, +0x280, +0x1888 and +0x188c.
- **S-H020 — Is the sample rate constant?** The clock re-reads 44,100.0 from a `.data` double
  every block; no code was found that writes it, but a computed-address write is not excluded.

## Sample player

Where the 1.60 sample-player work stands (started 2026-12-16; emulated results reviewed by the worker/critic loop
on 2026-12-15/16). The TIME STRETCH OFF engine and the pitch law are reconstructed (status table in
[sample-player/README.md](sample-player/README.md#status)); the evidence is in the
[sample-player findings ledger](../research-notes/AE-sample-player/findings-ledger.md) and every `A-H0xx` ID is
defined in [the hypotheses list](../research-notes/AE-sample-player/hypotheses.md).

### Next

- **FGPR gaps**: the voice-start reset (the model starts from a captured image), the segment-index 0 → 1 switch
  (static only; a hi-hat-like signal at t = 2 would exercise it), the 220.5 drift branch, reverse, end of source and
  zero speed (A-F028, A-F031).
- **Follow-ups from A-H005, A-H016 and A-H006** (all three answered: A-F032–A-F041). Which thread opens and closes
  the sample reader, i.e. when "TimeStretch is Not Ready" can happen in practice (A-F032); the per-voice pitch path
  `+0x170` → `0x1648d4` (A-F036); a stop through a real release envelope, and what the real reader returns past the
  sample end (A-F037); the Scratch engine's ~3 blocks after a switch to M.TMP (A-F038); which runtime events reach the
  sample-BPM writers `0x15d7c4` / `0x15ff74`, and the info-file field mapping (A-F039, A-F040).
- **Follow-ups from A-H007** (answered for OFF mode, forward: A-F043–A-F047). Loops in RESMPL and M.TMP; parameter
  locks and LFO offsets on the region fields; the loop-sync offset `PU+0x180`; a region change during a voice;
  what the real caller leaves in output blocks the voice does not write. On a unit (2026-12-16) the loop wraps to
  LOOP START at the sample end with no level change (A-F102).

- **Follow-ups from A-H008–A-H011** (answered: A-F048–A-F064). Reverse: a retrigger while the earlier voice still
  sounds; the loop-sync offset in reverse; the toggle event path. Envelope: a curve change during a stage
  (static only); a norm between index steps. Volume: ~~why VOLUME 50 → 25 measured −12.0 dB~~ (answered: the mixer fader, A-F086; on the unit A-F170); the scene path that rewrites the volume input without re-latching it
  (A-H017). Glide: sequencer-side producers of successive pitch locks; M.TMP. On a unit, reverse plays from the end
  (A-F103) and, on an untrimmed sample, matches the source to within 0.1 sample (A-F121); a trimmed sample's reverse
  mirrors the region on screen, and A-F119's near-silent take was the short amp envelope (A-F122).

- **Follow-ups from A-H012 and A-H013** (answered: A-F065–A-F078; the unit readings A-F108–A-F126 agree). LFO:
  which MIDI message each MIDI destination sends; round 5's one early Trigger take (A-F115); the scene path in
  A-H017. Choke: HALF steps, pitch ≠ 0, the project-load path, the render order that puts the close in the same
  block (`likely`), and 79 frames that differ only in the sign of zero.

  Unit LFO round 7 (A-F140–A-F145):
  - VELOCITY has no effect, even where the VELOCITY setting does change the level (corrected in round 8: the LFO was
    0 at every note-on, A-F150).
  - LENGTH moves about 19 frames per DEPTH step on the test track.
  - LOOP START shortens the loop in both half-cycles.
  - START is sampled at note-on, so it does nothing in Trigger mode (SINE, phase 0).
  - HOLD changed no note length (corrected in round 8: that take ran on ATTACK, A-F146).
  - PHASE OFFSET runs 0–99.

  Round 8 (A-F146–A-F153, S-F072, S-F073, F230), with the `LfoProcessor` traced in the code:
  - The speed law is period = 62.5 + 15,937.5·(SPEED/127)² ms, and DEPTH gives an amplitude A = round(100·d/63)/100.
  - VELOCITY, ATTACK, HOLD and RELEASE all work, about 2 steps per DEPTH step. They are fixed at note start, which is
    why round 7 saw no VELOCITY effect.
  - SEND AMOUNT moves ±round(127·A) steps, every block. An FX parameter gets + A × its range, every block (F230).
  - A MIDI track's LFO on CC1 PARAMETER 3 sends that MIDI CC (CC2 and the other parameters by code only; PITCH BEND
    sent nothing in one try).
  - PHASE OFFSET sets the start phase to OFFSET/100 of a cycle and jumps a running LFO there.
  - Trigger On picks FULL or FULL + HALF steps (`static`; no difference on the unit, where 1.60 makes no HALF steps).

  Round 9 (A-F154–A-F157, S-F074, F231, F232):
  - LENGTH (LOOP ON, negative half) moves the loop end by A × the loop body (three loop sizes).
  - START shifts the whole window by A × (sample length − START), read at note start (three START settings).
  - The LFO phase restarts when the transport starts, in every mode; Sample & Hold holds the running LFO at each step.
  - PITCH BEND and AFTER TOUCH are sent once the parameter's ACTIVE button is on (S-F074).
  - The compressor gain is whole dB (F231); the other effects' conversions come from the code (F232).

  Round 10: LENGTH's positive half moves the loop end by A × (sample end − end) (A-F158). Delay TIME and Lo-Fi
  PREAMP were measured (F234), and the compressor follows its stepped gain over long notes (F233). Trigger On with HALF
  steps is not testable on 1.60.

  The phase reset at PLAY was traced in the code (A-F159).

  Round 11 (2026-12-17): six insert effects' own knobs match their models on the unit (F240–F246; not under the
  LFO; Distortion DYNAMICS rough, F242 open), and incoming Start / Continue under INTERNAL sync did not start the transport (S-F080).
  Round 12: F242 located after the track fader (F247); DYNAMICS, FEEDBACK and fast Phaser rates match (F248–F250). FA followed
  by clock under INTERNAL did not start the transport either (S-F081). Pause and resume keep the LFO phase
  (A-F173), and the VELOCITY setting applies at note start (A-F172). Still open: COUNT IN on the unit (answered in round 14, A-F174).
  Round 14 (2026-12-18): the saturation sits before the MASTER knob (F253); with SYNC SOURCE SELECT = DIN MIDI, FA followed
  by clock starts the transport (S-F082), so S-F081's INTERNAL result is the sync-source gate. With COUNT IN = 1 BAR the LFO resets at bar 1, not at PLAY (A-F174).

  Still open on the unit: the FX destinations under the LFO, and incoming MIDI Start / Continue under DIN sync
  and the LFO phase (A-F159; S-F082: Start starts the transport, LFO not recorded).

- **Follow-ups from A-H014, A-H017 and A-H018** (answered: A-F079–A-F093). Decoding: whether the browser or import
  converts files before the loader; the full 65,536-page pool. Scene: ~~a ramp at the track-mixer level~~ (answered: 100-sample
  ramps of volume, pan and send, A-F095); loops, pitch ≠ 0 and other stretch modes. VOLUME: how the panel knob reaches the fader; the ramp start
  against CC arrival on the unit's threads.

- **Follow-ups from A-H019–A-H022** (answered: A-F094–A-F100, A-F201–A-F209). Track chain: whether the running app
  registers every track with the scene switcher (`likely`); the Sequencer / MultiTrackUnit and the bus sum in one run.
  MIDI notes: where the unit's +11.25 and +23.0 semitones at notes 60 and 72 come from (S-F059; the code gives +12 and
  +24). Voice allocation: the unresolved indirect calls; the start-up builder's re-use branch.

### Open

- **A-H015 — Unit check** of each model; the OFF-mode null test is at about −42 dB, short of the −60 dB target, and
  the +12 take needed a start offset beyond the carried fraction its recording could explain.
  **First unit audio checks (2026-12-16)**, from the
  [unit checks](sample-player/README.md#unit-checks-physical-unit-not-loop-reviewed):
  - The 44-sample hand-over is confirmed on one unit (S-F050): the fade and hand-over hold in the output at
    44.4 ± 1.3 samples, n = 7 (S-F061). The absolute onset delay was not measured.
  - Pad hits while stopped land at a fixed offset within the 64-sample block (S-F062).
  - Incoming notes 47, 36 and 24 on a track at pitch −24.0 play exactly like note 48, and 49 is +1.00 semitone (S-F059).
  - The pattern-switch double step 0 (S-F047) is now measured: after a switch the wrap came 50 ± 1 samples late,
    with a quiet early copy of the sample start 61–62 samples before the main attack (S-F063, o ≤ 19 branch only;
    the copy's position does not match the model). With a sharp-onset sample its position matches the model and it
    is absent for o ≈ 19–23 (S-F065). A first try, on the full mix, was inconclusive.
  - The PEQ start-up dip (H030) is now measured, at the first switch-on only: the gain fell to ≈ 0.44 (−7.2 dB) and
    stayed below 0.9 for ≈ 1.3 ms (F226, `likely`). An earlier try saw no dip, but there the activation instant was
    not observed (F225). Later rounds superseded this depth (F227, F228; see H030 under Effects).
  - Envelope times, the GATE release and the per-mode CPU cost were measured (A-F101, A-F104, A-F105). Capture
    list: [unit-captures-2026-12-16.md](../research-notes/AE-sample-player/unit-captures-2026-12-16.md).
  - The recorder ran 63 ppm slow against the unit, which matters for any timing check over many bars.
- Can RESMPL reach cents beyond the pitch tables (A-F003)? `likely` not through the UI.
- **Where M.TMP's lower CPU cost comes from.** On one unit, one voice costs about 85k cycles per block in M.TMP
  against about 100k in OFF and RESMPL, while the stretch-engine code itself costs about the same in all three
  (physical-unit, one unit; [unit checks](sample-player/README.md#unit-checks-physical-unit-not-loop-reviewed)).
- **Why voice work moves between threads by mode.** In OFF and RESMPL most of a voice's cost lands on one
  `AudioWorker` thread; in M.TMP it lands on the main audio thread (physical-unit, one unit). Which code hands the
  voice to a worker, and why M.TMP does not, is not traced.

## Control panel

Where the 1.60 control-panel work stopped. Transport, the input record, the output frame and both
panel MCUs are mapped (status table in [control-panel/README.md](control-panel/README.md#status)).
The evidence is in the
[control-panel findings ledger](../research-notes/P-control-panel/findings-ledger.md) and the
[hypothesis table](../research-notes/P-control-panel/hypotheses.md). In order of value for the
least risk:

1. **Name the LEDs without hardware.** Trace PANELCOM1's port drivers (`0xc550e`, `0xc5664`,
   `0xc58b0`, `0xc5e0a`) from the unpacked arrays to the port pins. Then match the pins to the
   panel board in the service manual. This turns "RGB k0–15 are the step keys" (*likely*) and the
   single-LED indices into named LEDs. Static only.
2. **Stub-free PLAY/STEP in the emulator.** ~~Find what sets the sequencer's `AsyncTaskBox`
   thread-id words~~ — answered statically (P-F93, 2026-12-17): the audio thread (*likely*) binds
   both boxes to itself in `HexaTrackAudioSystem::processBlock` and `Sequencer::processBlock`, in
   the normal running states, and runs the queued tasks there. ~~Still open: running those
   processBlock calls in the panel harness~~ — done in emulation (P-F94, 2026-12-17): with the
   audio start moved before the UI build and a Qiling futex fix, PLAY and STEP 1 go through the
   audio thread and match P-H17's predictions with the stubs off. Still open: the same with the
   UI built first, which needs an X display in the harness
   ([emulation.md](control-panel/emulation.md#the-dispatch-stubs)).
3. **Pads and DSF ACTIVE output.** Supply a valid `/root/data/padcalibration.xml` to the
   emulated root (all 16 `CALIB_VALUE_PAD` in 48–504) and re-run a pad hit. The DSF LED needs
   `DaveSmithManager::process` to run, which needs an audio callback.
4. **P-H12: emulate the M16C MCUs.** This is a large job, but it would turn the code-level MCU
   findings P-F11–P-F24 into emulated ones and settle the `0x05` b6 precedence.
5. **On a unit (owner only).** Partly done on 2026-12-15 without stopping the application: the
   input side was recorded with single-thread `strace` over a netdbg root shell
   ([real-unit.md](control-panel/real-unit.md)). Still to do: the remaining 12 pads, the
   other keys, DSF DRIVE/HIGHPASS sweeps, and the **output** side (read the frame behind the
   `ioctl` pointer, for example from `/proc/<pid>/mem`, to name the LEDs). Keep byte 0 of
   anything sent below `0xF0` ([panel-mcus.md](control-panel/panel-mcus.md#update-mode-latch)).
   *Update:* the output side and the DRIVE/HIGH PASS CUTOFF sweeps were done the same day (P-F66–P-F73), and
   since 2026-12-16 the remaining keys and pads can be exercised by a computer through the input hook
   ([input-injection.md](input-injection.md)), which never sends anything to the panel MCUs.
6. **~~What drives `0x2C`/`0x2E`~~** — answered: the LCD touchscreen (P-F80,
   [input-injection.md](input-injection.md#5-the-touchscreen)). Still open: why the strip reported in PITCH
   mode but not in the other modes tried.
7. **SHIFT+STEP and SHIFT+PATTERN.** SHIFT+STEP 1 blinked STEP 1 once (P-F72) but toggled the step steadily
   when re-tested (P-F81); what SHIFT+PATTERN mode is for is unknown. Both can now be explored hands-off
   with the injector, reading the output frame and the screen.

## Subsystems

The parts of the app outside the DSP, sequencer, player and panel, first mapped on 2026-12-16:
[subsystems/](subsystems/README.md). Mostly static; the slice-grid law is emulated. Open questions SS-H01–SS-H14 with
their next tests are in
[research-notes/SS-subsystems/hypotheses.md](../research-notes/SS-subsystems/hypotheses.md). First in line:

- **SS-H01:** the master DAC converter's scale, shift and noise-shaping setting (static, or one read-only memory read).
- **SS-H02:** which jack each AK4458 slot pair drives (unit: a recording per output).
- **SS-H03, SS-H04:** a USB MIDI keyboard on the host port, and when MIDI devices are rescanned.
- **SS-H05:** what standby turns off. The delay is found: 4 hours (SS-F32).
- **SS-H10:** the sample memory budget and where the 64-second import limit is checked (256 slots and the 2,822,400-frame constant found, SS-F35, SS-F37).

## Questions only the original researcher / owner can answer

These were open on the research side and are recorded here so a successor knows
they are gaps, not oversights:

- **Firmware provenance:** exact download URLs and any publisher-published hashes
  for the held `.UPD` files were never recorded. A successor should re-download
  from the official source and re-verify against
  [firmware-reference.md](firmware-reference.md). (The current 1.60 download page is
  <https://support.alphatheta.com/en-US/articles/4405128836121>, checked 2026-12-12.)
- **Target hardware:** the first physical observation (U-F100) was on a unit
  running **OS 1.5**. All physical work from 2026-12-15 on (netdbg, Pro DJ Link,
  the control panel, RAM writes, synthetic input, the system survey, locks and
  MIDI clock) was on **one 1.60 unit**, the release most of the static and
  emulation work targets. Physical claims must still be bound to the release
  installed when they were made. Board revision is unknown.
- **No off-device backup of the raw research was verified.** Large evidence
  (disk images, captures, native Ghidra databases) is deliberately **not** in
  this repository (see CONTRIBUTING.md); it exists only in the original private
  research tree.

## Things deliberately left out of this release

- Decoded firmware trees, `.UPD` files, `EP085_Main_R`, `.mot` panel firmware.
- Ghidra native project databases (`.rep`/`.gbf`) — excluded; the portable
  labels + import script in `symbols/` replace them.
- Guest disk images and framebuffer captures of the running firmware.
- Bundled third-party tool builds (QEMU, glib, XQuartz, Python). The emulator
  *code* is published in `emulation/`; you build or install the tools yourself.
- The USB update / diagnostic-drawing emulator arm, whose update carrier was
  produced with the real firmware key.
- Internal coordination notes and historical session prompts.

If you need any of those to continue, you will need to reproduce them yourself
from firmware you obtain and tools you install.
