# Findings

What this research established about the Pioneer TORAIZ SP-16, organised by
capability, with an honest confidence level on each. Read the confidence labels
literally.

**Confidence labels**
- **Verified** — reproducible from files, checked more than one way.
- **Supported (static)** — a defensible reading of the binary/scripts; not run.
- **Demonstrated (emulator)** — observed in a substituted software environment
  (QEMU/Qiling with stubbed audio/devices/timers), **not** on hardware.
- **Partial / Blocked / Unknown / Not attempted** — as written.

> A run completing, a host fixture passing, or a research scope being accepted
> does **not** establish the feature it was aiming at. Emulator behaviour is not
> hardware behaviour.

## Platform and hardware (from the firmware and the service manual)

- **Verified:** SoC is NXP i.MX6Q (manual part MCIMX6Q5EYM10AD); the shipped
  software targets the i.MX6Q family. Binaries are ARM EABI5, armv7-a/softfp/neon.
- **Verified:** Linux kernel self-identifies as `3.0.101-2790-gc248ed7`; U-Boot
  2009.08-svn; BusyBox 1.20.2; glibc 2.13 toolchain. ALSA (alsa-lib 1.0.24.1).
- **Verified (documentary):** named DDR3, NAND and eMMC parts; two panel/sub
  MCUs (M1/M2); pad calibration + MAC data live in NAND per the manual.
- **Unknown (from documents alone):** actual RAM/NAND/eMMC geometry, enabled core
  count/clocks. **Measured later on one 1.60 unit (2026-12-16):** 1 GiB RAM, 4 cores at
  996 MHz (`performance` governor), a 256 MiB Macronix NAND, a 7.28 GiB eMMC with empty
  read-only boot areas, the kernel configuration identical to the GPL `.config`, both
  kernel banks equal to the official 1.60 uImage, and the application's thread/core/priority
  layout and ALSA geometry (64-frame periods): [system-survey.md](system-survey.md).

## Firmware containers and versions

- **Verified:** six releases (1.20–1.60) decode to ISO 9660 / Rock Ridge with
  validated tar and SquashFS payloads. Format and hashes: see
  [firmware-format.md](firmware-format.md), [firmware-reference.md](firmware-reference.md).
- **Supported (static):** a cross-version function-correspondence *pilot* on
  1.30→1.31 looked at two "reader" candidates. One unload candidate was
  byte-identical; the load candidate differed at ten call sites. 298 instruction
  records matched the original ELF bytes. **Callee/receiver semantics and all
  other functions/versions were not established** — this was a pilot, not a diff.

## Boot and application startup

- **Verified (static):** boot chain is U-Boot → kernel (A/B kernel slots
  declared) → BusyBox init → `rcS` → `rc.local` → `/root/pdj/apl_start`, which
  launches `EP085_Main_R` (and loads `snd-din-midi`, `midi_thru`). `apl_start`
  has a test-mode branch.
- **Verified:** `EP085_Main_R` is a ~12 MB, 32-bit ARM, dynamically linked,
  stripped ELF. "Stripped" means names/debug info removed — machine code,
  runtime symbols and some strings remain. No original application source was
  found anywhere in the shipped material.
- **Demonstrated (emulator):** in one bounded 1.60 run, the application's
  initializer and wrapper returned, dispatch proceeded, and a stable 800×480
  HOME screen was produced and stayed pixel-identical through the observation.
  The environment stubs audio/devices/syscalls and has known timing defects. It
  is **not** authentic board boot or a playable sampler. Harness (reference
  code): [`emulation/app/`](../emulation/app/).
- **Demonstrated (emulator):** one tagged TRACK-2 input was consumed by original
  handling and changed the selection; a separate tagged HOME→MIXER tap reached
  original handlers and produced a distinct 16-fader Mixer screen. Redraw
  latency was not measured.
- **Partial:** on the Mixer "Send" control, the widget identity/listener and
  active ownership were pinned down (the input record is 128 bytes with a
  reflected 0x8408 checksum over 124 bytes; only type 1 reaches the input
  callback). **No** successful Send gesture, encoder parameter edit, or live
  panel-record delivery was demonstrated — preparation is not delivered input.
- **Where the Mixer Send work stopped (C-ui-input).** The first live Send run
  stopped when its observer failed before the gesture, and the roster run read the
  Send widget's identity in guest RAM but no listeners. The later identity run
  passed: two same-owner listener snapshots 7 s apart, the Send widget's identity
  confirmed, Send = 0 with bounds 0–127 (UI range 0–128), and six identical MIXER
  screens over 600 s; the corrected passive panel run also passed. What stayed
  open is the positive Send edit: it was never made ready, and the async-model
  attempt at it was blocked and its partial findings excluded as unverified. On
  hardware it is
  partly overtaken: on one 1.60 unit a RAM hook turned encoders and tapped the
  touchscreen through the application's real input path
  ([input-injection.md](input-injection.md)), though a Send edit was not
  specifically recorded there.
- **Where the start-up work stopped (B-app-startup, 38 notes).** Start-up was
  pushed forward one bounded run at a time (font discovery completed, the
  Expose/paint chain followed, timer and ProjectManager waits honoured, worker
  completion accepted). By the editor's labels, 15 of the 38 notes end partial,
  blocked or failed, 9 demonstrated a step in the emulator and the rest are static
  findings, preparation or host tools; none reached a full start-up. The HOME screen
  and inputs above come from the later input-focused runs. A full start-up with
  audio, devices and timing not stubbed was never shown in emulation. The notes
  are indexed in [research-notes/README.md](../research-notes/README.md).

## The "Normalize" study (add a normalize-sample feature)

- **Working host tool (Verified on host):** a standalone WAV peak normalizer plus
  an independent oracle and a 278-check synthetic suite. One exact rational gain
  from the whole-file/all-channel peak, −1 dBFS target, ties-to-even rounding,
  exact silence preserved, unsupported inputs refused. Shipped here:
  [`tools/normalization/`](../tools/normalization/).
- **Supported (static):** 1.50 reader/cache behaviour — a same-path reload can
  return old cached PCM while another holder survives; releasing all holders
  lets fresh PCM load. Save/writer paths distinguish project serialization from a
  separate resume file; several writer paths have unchecked returns / incomplete
  late-error coverage, so "stock success" is not proof of a durable commit.
- **Blocked:** integrating normalize into the firmware's sample lifecycle. A full
  construction-window observation found **zero** roster members; the producer/
  owner/lifetime protocol needed for a legal all-owner reload was never pinned
  down. A separate disposable macOS prototype wired selection→normalize→preview→
  Keep/Discard in a small PCM16/APFS envelope, but human listening and DAC
  fidelity were never confirmed, and it is **not** firmware behaviour.
- **Where it stopped (D-normalize).** The static tranches 09a–09d each stopped at
  their first decisive gap; 09e was a static review and 09f–09h bounded discovery.
  The lifecycle decision (2026-10-10) recorded that no replacement is admissible
  until a real roster member's producer, lifetime and completion are known; the
  observation of the whole construction window (2026-10-11) then found zero
  members (bounded negative evidence, not proof that none register later), and
  integrated firmware work was deferred. Nothing has resumed it. The host normalizer is the usable result.

## USB, updater, and diagnostic emulation (1.50 line)

- **Supported (static):** observed USB-B MIDI/mass-storage gadget modes and the
  whole-eMMC export path; the USB-A updater checks a package marker + CRC32
  before mounting and running its `update` program. This is **not** cryptographic
  authentication, and **no** command shell or arbitrary code loading was shown.
- **Supported (static):** the 1.50 project save path — fixed hidden staging
  name, leftover-safe, fsync before replace, but not atomic; a failed final
  rename leaves the project only as a hidden dot-file, which the unit's lists
  don't show. Details: [storage.md](storage.md). 1.60 identical.
- **Supported (static):** resume — `System/data.rsm` is normally a byte copy of
  the last saved/loaded project, always on; an empty `System/resuming` directory
  guards the boot-time load and quarantines a broken resume file to
  `System/crashed/`. Details: [storage.md](storage.md).
- **Supported (static; matched in emulation):** the eMMC layout and first-boot
  format — partition 1 type 0x83 at LBA 16, BusyBox 1.20.2 FAT32 with
  recognisable boot-sector fields; the format check does not wait for the
  partition node (outcome on real units unknown). Details: [storage.md](storage.md).
- **Demonstrated (emulator), partial:** a QEMU build executed original
  kernel/init/rootfs/application paths using explicit SD aliases and
  backlight/GPU substitutions, reaching a repeatable checkpoint defined by
  missing audio, a SIGSEGV, and a missing MTD partition. A VM-only ARM diagnostic
  wrote tags to, and read bytes back from, the guest framebuffer, and a fresh
  no-USB boot of the retained disk reached the same checkpoint. **Physical
  scanout, a healthy UI, authentic board behaviour, NAND recovery, and any
  deployable modified firmware remain unproven.** The boot-to-app-launch part is
  reproducible with [`emulation/board/`](../emulation/board/) (the USB/diagnostic
  arm is not included).
- **Where E1 and E2 stopped.** The three E1 board-emulator studies all end
  *partial*: original boot and app launch reproduce, the diagnostic draws and
  reads back the framebuffer, and no faithful, usable UI was reached. The six E2
  notes (1.50 updater, USB visibility, diagnostic) are not published, by the
  owner's choice; their conclusions are the bullets above
  ([E2 summary](../research-notes/E2-updater-usb-diagnostic-SUMMARY.md)). The
  1.60 package work went further, in emulation:
  [upd-agent-guide/](upd-agent-guide/README.md).

## Effects (1.60)

Full detail, evidence IDs and a per-effect status table: [effects/README.md](effects/README.md).

- **Supported (static):** all effects processing is CPU code in `EP085_Main_R`, on
  the path that produces the ALSA output. The application has no FX offload device
  (kernel codec drivers not examined). The call chain from JUCE's ALSA thread through
  the audio graph and `CompositeFxUnit` to the Master and Send effect processors is
  traced edge by edge, and so is the whole engine from each track to the DAC pairs and
  the headphone output ([effects/signal-flow.md](effects/signal-flow.md), F095–F114,
  F187–F191, F209–F213).
- **Supported (static; confirmed in emulation):** each effect processor builds one
  object per effect type and switches by index, translating stored effect IDs through
  fixed tables. Every effect implements the `EffectBase` interface: parameters through
  vtable slot 14, the shared dispatcher in slot 18, and the per-effect audio entry in
  slot 25. Activation and the dry/wet mix are shared `EffectBase` stages, not part of
  the effects. A 10 Hz first-order high-pass on the wet signal is a further shared
  stage, but the processors switch it on only for Chorus, Flanger, the multi-mode
  filter, LoFi, Distortion and Phaser (F141, F147).
- **Demonstrated (single-function emulator):** all twelve live effect algorithms are
  fully reconstructed: signal flow, every parameter formula, the object layout and
  the lifecycle. Their Python models in [tools/fx/](../tools/fx/README.md) are
  bit-exact to the 1.60 routines run one at a time in an emulator, including
  adversarial review cases, and also end to end through the real shared wrapper
  (F151). Pages: [Chorus](effects/chorus.md), [Flanger](effects/flanger.md),
  [2-band EQ](effects/parametric-eq.md), [multi-mode filter](effects/multimode-filter.md),
  [Insert Delay](effects/insert-delay.md), [Send/Master Delay](effects/send-delay.md),
  [Reverb](effects/send-reverb.md) (an own design, not Freeverb), [LoFi](effects/lofi.md),
  [Distortion](effects/distortion.md), [Compressor](effects/compressor.md) (Insert and
  Send, shared core), [Phaser](effects/phaser.md), [Ducker](effects/ducker.md) (driven by
  sequencer triggers, not by audio) and the [shared oscillator](effects/oscillator.md).
- **Demonstrated (single-function emulator):** the shared
  [`EffectBase` wrapper](effects/effectbase.md) (activation gate, dry/wet, post-stage,
  skip/clamp, resets), the [Insert, Master and Send processors](effects/fx-processors.md)
  (type switch, bypass, disable, tempo feed), the track mixer, the send and master
  buses, the device output stage and the headphone router are modelled bit-exactly
  ([signal-flow.md](effects/signal-flow.md)). The parameter path from the UI and the
  project file to each effect ([parameters.md](effects/parameters.md)) and the
  floating-point environment ([numerics.md](effects/numerics.md): FPSCR flush-to-zero
  off, which libm routines are correctly rounded) are settled for the modelled
  routines.
- **Supported (static):** `PerformanceFxLoFi` exists but is never constructed in 1.60
  (F128). Eight FX popup items (Limiter, Ring mod, Tremolo, Auto pan, Auto wah, Vinyl
  brake, Trans, Roll) have no DSP class (F131).
- **Shown on a physical unit (2026-12-16):** the FX popup offers 11 items in each context
  and never shows those eight. Insert: NONE, CHORUS, FLANGER, 2 BAND EQ, FILTER, DELAY,
  LO-FI, COMPRESSOR, DISTORTION, PHASER, DUCKER. Send and Master: NONE, DELAY, REVERB,
  CHORUS, FLANGER, 2 BAND EQ, FILTER, LO-FI, COMPRESSOR, DISTORTION, PHASER (F214). SHIFT +
  one encoder detent gives the fine step (PITCH 0.1 instead of 1.0) and the normal step on
  integer parameters (F215). One ALSA period is 64 frames on the unit (H016). A one-time
  dip at a 2-band EQ slot's first switch-on, as F153 predicts, is measurable in the unit's output
  (about −7 dB for about 1.3 ms on a quiet passage; none at the second switch-on; `likely`, F226),
  and recurred on a second never-used slot (−2.5 dB for 2.3 ms; `likely`, F227); both depths are
  superseded by F228: on a sustained signal after a power cycle, four fresh slots dipped to 0.68–0.83
  (32-sample RMS ratio) for 64–160 samples, comparable to F153's emulated dip (`likely`).
- **Not done:** LFO → FX parameter modulation, per-step FX parameter locks, and the ALSA
  copy stage. None of the DSP models was null-tested
  against audio from a real SP-16 (F226 is a level measurement, not a null test). Round 11 (2026-12-17) compared six
  insert effects with their models on the unit by magnitude response and delay trace (F240–F246): Filter, EQ,
  Distortion (except DYNAMICS), Chorus, Flanger and Phaser agree; a voice at VELOCITY 40 or above, boosted about
  +20 dB by an insert, saturates somewhere (F242). Round 12 placed that after the track fader, at a fixed output
  level (F247, `likely`). It also matched Distortion DYNAMICS (F248), Flanger FEEDBACK at zero delay (F249) and faster Phaser
  rates (F250). Round 13: the swept Flanger matches at FEEDBACK 0–100 but not 127 (F251), and the Phaser at RATE CC 6
  follows the model's sweep (F252). Round 14: the saturation comes before the MASTER knob (F253). Open questions:
  [open-questions.md → Effects](open-questions.md#effects).

## Sequencer (1.60)

Full detail, a per-topic status table and the validity domain of each result:
[sequencer/README.md](sequencer/README.md). Sequencer findings are cited as `S-F0xx` and
defined, with their evidence, in the
[sequencer findings ledger](../research-notes/S-sequencer/findings-ledger.md); `E-F###`
there means effects finding F### above.

- **Supported (static; confirmed in emulation):** the sequencer is ordinary ARM code in
  `EP085_Main_R`, on the audio thread, inside the same JUCE ALSA callback as the effects,
  in 64-sample blocks at 44,100 Hz (E-F012–E-F014). Three objects keep time: a
  `ClockManager` (tempo), a `PlayHeadManager` (play position) and the `Sequencer` (play
  state, which steps fire), run once per callback in that order in the audio system's
  pre-processing chain (S-F005, S-F007). The `Sequencer` object is 0x1890 bytes with nine
  interfaces (S-F001, S-F002).
- **Demonstrated (single-function emulator):** the clock and the step times, for internal
  sync. The clock is a quarter-note accumulator (64 × bps per block, tempo clamped to
  60…220 BPM, loop wrap by `fmod` of the pattern length; S-F008, S-F009). A step's time is
  its index × 0.25 QN plus a nudge in 1/192 QN and a swing offset (S-F012). Each block
  tests at most three steps per track and fires those inside the block at sample offset
  clamp(trunc(64·Δ/L), 0, 63) (S-F010, S-F015). The dispatch model is bit-exact on
  11,845 + 3,233 events, 9,501 + 2,892 of them with swing (S-F012–S-F020). Pages:
  [clock and transport](sequencer/clock-and-transport.md),
  [step timing and swing](sequencer/step-timing-and-swing.md).
- **Demonstrated (single-function emulator):** swing is one value per project (0…100,
  default 0) that delays the odd 16ths by up to a third of a 16th, also on retrigger
  repeats (S-F013, S-F017, S-F018, S-F020). Nudge is a per-step lock (lock 10) over a
  per-track default (−47…+47 × 1/192 QN); that the track default is per scene is *likely*
  (S-F021–S-F025). There is one step count per pattern (4…64), shared by all 16 tracks: no
  per-track length, scale or polymeter (S-F016, S-F024). Page: [nudge](sequencer/nudge.md).
- **Demonstrated (single-function emulator):** one tempo per project (`projectBpm`); every
  input goes through one clamped setter, and a change takes effect in the next block
  without a position jump (S-F026–S-F031). **Supported (static) only** for external sync:
  the MIDI clock and Pro DJ Link paths are known by addresses only. Page:
  [tempo](sequencer/tempo.md).
- **Demonstrated (single-function emulator):** the 152-byte step record, the lock-word
  packing and its five writer/reader families, the step matrix in memory and in the file,
  and what each lock slot means per track type at the receiver layer, all bit-exact
  (S-F032–S-F040). Page: [StepData and locks](sequencer/stepdata-and-locks.md).
- **Demonstrated (single-function emulator):** trigger types 15 FULL, 11 HALF, 8 PARAM,
  0 RELEASE and 9, 10, 12 at the receiver layer; only 15, 8 and 0 are produced by 1.60
  code; the names of types 9 and 12 are a *guess* (S-F041–S-F043). Page:
  [trigger types](sequencer/trigger-types.md).
- **Demonstrated (single-function emulator):** 16 scenes × 16 patterns; a pattern or scene
  change is released at the next quantise point and always restarts at step 0; the
  arrangement sections advance as modelled (S-F044–S-F048). Page:
  [patterns, scenes and arrangement](sequencer/patterns-scenes-arrangement.md).
- **Demonstrated (single-function emulator), in a stated domain:** a dispatched step goes
  to the track's receivers with its sample offset and trigger type (E-F193); on a sample
  track (one voice per track) a FULL step is heard 44 samples after that offset, bit-exact
  through the real player code (S-F049–S-F051). Page:
  [voice triggering](sequencer/voice-triggering.md).
- **Shown on a physical unit (2026-12-16):** a lock lasts until the next programmed step on its track; the SP-16's
  response to MIDI Clock, Start, Continue, Stop and Song Position, and what it sends as clock master (S-F052–S-F056). Page:
  [locks and MIDI clock](sequencer/locks-and-midi-clock.md).
- **Partly shown on a physical unit (2026-12-16, third session):**
  - MIDI note output and input: channel, velocity, the note-off timing of pad hits and steps, STOP's All Notes Off,
    note → track and pitch, and CC 7 / 10 / 32 scaling (S-F057–S-F060).
  - The 44-sample voice hand-over, measured in the output, and pad hits while stopped landing at a fixed offset in
    the block (S-F061, S-F062).
  Pages: [midi-implementation.md](midi-implementation.md) and
  [voice triggering](sequencer/voice-triggering.md#checked-on-a-unit-2026-12-16).
- **Measured on a physical unit (2026-12-16):** the double step 0 of a pattern switch (S-F047): the step after a
  switch came 50 samples late, with a quiet copy of the sample start before it, though not where the model puts
  it (S-F063). Round 5 with a sharp-onset sample: the copy sits where the model puts it, and is absent when the
  wrap is 41–45 samples late (S-F065, `likely`). With the transport running a scene switch restarts the pattern
  with the new scene's volume from the first hit, no fade (S-F066, `likely`).
- **Not done:** retrigger and realtime input, mute and solo, and the rest of MIDI note output and input
  (S-H013–S-H015, S-H017, S-H040). Threads, the UI, MIDI and external sync were not
  emulated; apart from the 2026-12-16 lock, MIDI, audio and step-0 tests, nothing was measured on a physical SP-16. Models:
  [tools/seq/](../tools/seq/README.md). Open questions:
  [open-questions.md → Sequencer](open-questions.md#sequencer).

## Sample player (1.60)

Work in progress: [sample-player/README.md](sample-player/README.md). Findings are cited as `A-F0xx` and defined in
the [sample-player findings ledger](../research-notes/AE-sample-player/findings-ledger.md). The emulated results were
**reviewed by the worker/critic loop on 2026-12-15/16** (independent critic re-run, planted errors), with
corrections; the unit results come from one unit and one sample and were not re-run.

- **Demonstrated (emulator), and read on a physical unit:** every track's `PlayerUnit` has a time-stretch manager
  that builds three engines (Scratch, Scan, FGPR, about 323 KB of FGPR buffer per track) and a 3 ms crossfade
  between FGPR and Scratch. TIME STRETCH OFF, RESMPL and M.TMP are `PlayerUnit+0xb8` = 0, 1, 2; OFF and RESMPL
  render through the Scratch engine (RESMPL gets only the speed, never the pitch), M.TMP through the FGPR engine,
  which alone receives the pitch; Scan never ran (A-F001, A-F002, A-F009, A-F017).
- **Demonstrated (emulator), bit-exact:** the pitch ratio is a product of two float tables, not `pow()`, with a
  different range law per mode (A-F003); the OFF-mode engine is a float32 position accumulator, a 2× half-band grid
  and a 4-point cubic, with no anti-alias filtering when pitching up and a fixed gain drop and recursive low-pass
  sections when pitching down; bit-exact needs NEON flush-to-zero (A-F005–A-F008, model in
  [tools/player/](../tools/player/README.md)).
- **Demonstrated (emulator), bit-exact for constant-pitch voices:** the engine is one persistent object per track.
  The read fraction, gain and sections carry from voice to voice, and at pitch 0 a carried fraction decays by 15/16
  per frame (A-F015, A-F016, A-F018). Reviewed further: bit-exact on random 2–6-voice sequences, reverse included;
  the snap tests the signed ratio, so reverse at −1 is never snapped; a pitch change during a voice is dropped; stop
  and sample end leave the state carried (A-F035–A-F038).
- **Demonstrated (static + emulator):** "TimeStretch is Not Ready" means the sample reader has no source; that
  block is exact silence and the voice is held for one block. One track's player work has no cross-thread
  hand-off (A-F032–A-F034).
- **Demonstrated (static + emulator), bit-exact in OFF mode, forward:** the region is start + length, clamped to the
  sample. The loop wraps from the exclusive end to loop start with the read fraction carried and no crossfade;
  loops shorter than 128 frames are ignored, and such a voice never stops. With loop off the voice stops near the
  end (frames past it play unless a frame lands exactly on it), and the Amplifier is not touched (A-F043–A-F047).
  Reverse starts at the region end and loops inside the mirrored region with its own 128-frame gate; with the loop
  disabled it re-enters at the end below frame 0 (A-F048–A-F052).
- **Demonstrated (static + emulator), bit-exact:** the amp envelope. Curve 0 is linear and any other curve a cubic
  in double precision; hold shares the attack's counter; index 127 is an endless hold or a release that never
  decays; the times come from a closed-form table; the volume (the Amplifier factor 0.76454 is index 100) is the
  last multiply (A-F053–A-F057). "Velocity" is the volume index: lock 4 replaces it for one trigger on some
  trigger types, and clamp(volume + LFO, 0, 127) is latched at the Amplifier trigger (A-F058–A-F061).
- **Refuted (static + emulator):** glide. No glide reaches a sample track in OFF mode; CC 5 / CC 65 and the Glide
  box belong to the MIDI-CC list and the filter effect (A-F062–A-F064).
- **Demonstrated (static + emulator), bit-exact:** the sample BPM comes from the `.wav.dat`:
  60000 ÷ ((1000 ÷ 44100) × (frames ÷ (bars × 4))) at a fixed 44,100 Hz, accepted from 30 to 440.2, else 0 (speed
  1.0), or a power-of-two estimate up to 180 BPM when the info file is missing or stale (A-F039–A-F041).
- **Demonstrated (emulator), bit-exact:** RESMPL audio is that persistent Scratch engine run at
  ratio = ±clamp(tempo ÷ sample BPM, 0.25, 4.0), computed once per block, reverse included; pitch never reaches the
  engine in RESMPL. The Scan engine is built for every track but never renders in 1.60 (A-F019–A-F021).
- **Demonstrated (emulator), bit-exact from voice start:** M.TMP's FGPR engine is a time-domain splice stretcher
  (correlation-searched splices with a sin² crossfade of 320–1,600 frames) followed by a linear-interpolation
  resampler, so pitch = ratio independent of speed. The delay before a speed change is heard is the wait for the
  first splice. Some paths (voice-start reset, reverse, end of source) are not exercised yet (A-F022–A-F031). The
  persistent Scratch model (OFF and RESMPL) and the FGPR model are in [tools/player/](../tools/player/README.md).
- **Shown on a physical unit (one unit, one sample):** speed in RESMPL/M.TMP = project BPM ÷ sample BPM
  (`likely`, A-F010); recordings at +7 and −12 semitones fit the model better than the alternatives (A-F014); the
  read position's fraction carries over from the track's previous voice (A-F015, confirmed in emulation).
- **Measured on a physical unit, round 3 (2026-12-16):** CPU of one retriggered sample per stretch mode (OFF ≈ 100 k,
  RESMPL ≈ 102 k, M.TMP ≈ 85 k cycles per 64-frame block; the added cycles fall mostly on `AudioWorkerSC4` in
  OFF/RESMPL and on the ALSA thread in M.TMP, A-F101); loop wraps to LOOP START with no level change and reverse
  plays from the end (A-F102, A-F103); at the default curve, attack and release are linear in amplitude and take
  the same time for the same value, and GATE note-off starts the release (`likely`, A-F104, A-F105); volume 50 → 25
  is −12.0 dB (A-F106; the mixer fader law, A-F086). A CC 0 scene change did not register, so the scene crossfade was not measured (A-F107).
- **Measured on a physical unit, round 11 (2026-12-17):** track VOLUME follows the mixer table at `0x83e050` and
  VELOCITY the Amplifier law `0x3492f8`, both within 0.05 dB (VOLUME 127 down to 1, VELOCITY 127 down to 10;
  A-F170, A-F171; the same laws bit-exact in emulation, A-F085, A-F086). Incoming Start, Continue, Stop and SPP
  under INTERNAL sync had no visible effect (S-F080, `likely`). Round 12 (2026-12-17): Start followed by clock did nothing either (S-F081); round 14: with SYNC SOURCE SELECT = DIN MIDI the same input starts it (S-F082), and with COUNT IN = 1 BAR the LFO resets at bar 1 (A-F174). Pause and
  resume keep the LFO phase (A-F173); the VELOCITY setting applies at note start (A-F172).
- **Measured on a physical unit, round 4 (2026-12-16):** the track LFO on volume. SPEED is a period, ≈ ((SPEED + 1)/32)² s
  from 24 up (`likely` fit), and 16 Hz at 0. At volume 32 the volume swings ±2 × DEPTH steps (`likely`). Trigger
  mode starts at phase 0, and the seven shapes were measured (A-F108–A-F110). With the transport stopped a sounding
  voice was cut around a scene switch (`guess`, A-F111). CC 0 alone did not switch the scene; CC 0 + CC 32 did
  (S-F064). Hold does not start after the attack (`likely`, A-F112).
- **Measured on a physical unit, round 5 (2026-12-16):** the LFO's SYNC (SPEED in 16ths), its Trigger / Free /
  Sample & Hold modes, and DEPTH on volume (±2 × DEPTH steps at any track volume), pan (±DEPTH steps) and pitch
  (±DEPTH × 3/8 semitone) (A-F114–A-F118, mostly `likely`; page: [sample-player/lfo.md](sample-player/lfo.md)).
  With the transport running a scene switch cuts a MIDI-started looped voice abruptly (A-F113, `likely`). REVERSE
  on a trimmed sample mirrors the region on screen; one reversed take was nearly silent (A-F119).
- **Measured on a physical unit, round 6 (2026-12-16, both outputs):** PAN is a balance law on both outputs, and the
  LFO on pan swings ±DEPTH steps (A-F120); reverse on an untrimmed sample matches to 0.1 sample over 6,144 frames (A-F103's offset
  most likely an artefact, A-F121), and A-F119's near-silent reverse was the short amp envelope (A-F122); Trigger mode
  restarts within a few ms of each note's sound (A-F123); the SYNC list has exactly 12 entries (A-F124, `confirmed`); the LFO on
  volume clamps at 127 (A-F125). Mostly `likely`.
- **Demonstrated (static + emulator), bit-exact:** the track LFO runs once per block before the PlayerUnit; its
  speed law is 62.5 + 15,937.5 × (i/127)² ms (SYNC off) or 15,000/BPM × the sync entry; depth is d/63 (d/64 below
  0); pitch = trunc(x × 2400) cents, volume trunc(x × 127), pan and fader round(x × k); every destination and the
  lifecycle are modelled (A-F065–A-F074, [sample-player/lfo.md](sample-player/lfo.md)). Choke groups 0…7: the
  lowest triggering track of a group wins and the others get the 44-sample close from frame 0 of the block
  (A-F075–A-F078). Samples: .wav / .aif(f) PCM, 16 or 24 bit, mono or stereo, 44.1 kHz only (other rates refused,
  not resampled), at most 64.0 s each in a shared 256 MiB pool (A-F079–A-F083). Track VOLUME (CC 7) is the mixer
  fader, (i/100)² from 10 to 100 and +6.02 dB at 127, ramped over 100 samples; VELOCITY (CC 26) is the voice's
  Amplifier law; both match the unit within 0.05 dB, which resolves A-F106 (A-F084–A-F088; the unit's own fits, A-F170, A-F171). A scene change has no
  crossfade in the voice: a 44-sample close, then the new scene with the voice off (A-F089–A-F093); the track ramps
  the new scene's volume, pan and send over 100 samples from the same offset, and mute is a 128-sample fade after the
  voice (A-F094–A-F098). The step-0 pre-echo is the double step 0 in the player, leading by exactly 64 − o samples
  (A-F099–A-F100). Pads, MIDI notes and steps share one trigger path with the 44-sample hand-over at any pitch;
  MIDI notes 24–72 set the pitch per stretch mode, 0–15 trigger track n (A-F201–A-F204). One PlayerUnit per track,
  16 tracks: polyphony 1, no shared voice pool (A-F205–A-F209).
- **Not done:** the FGPR's voice-start reset; the per-voice pitch path, reverse in M.TMP, loops in RESMPL and M.TMP, the MIDI messages the LFO sends, choke on HALF steps, import conversion before the loader, and the unit's +11.25 / +23.0 semitones at notes 60 / 72.
  Open questions: [open-questions.md → Sample player](open-questions.md#sample-player).

## Control panel (1.60)

Full detail, a per-topic status table and the evidence behind each result:
[control-panel/README.md](control-panel/README.md). Control-panel findings are cited as
`P-F01`–`P-F55` and defined in the
[control-panel findings ledger](../research-notes/P-control-panel/findings-ledger.md).
"Demonstrated (emulator)" here means the **unchanged 1.60 application** running under
Qiling/Unicorn with a simulated panel device, not a single function, and not hardware.

- **Supported (static; demonstrated in emulator):** the application reaches the panel
  through one device, `/dev/subucom_spi0.1`, served by Pioneer's GPL `subucom_spi` driver.
  Input arrives through `read()` as 128-byte records. Output leaves through one
  `ioctl(fd, 0x40107000)` (`SUBUCOM_IOC_MESSAGE(1)`) per 128-byte frame. There is no `write()`
  on the device, and `/dev/subucom_spi0.0` is never opened (P-F01–P-F05, P-F24). Both
  directions carry CRC-16/X-25 over `0x00`–`0x7B`, stored little-endian at `0x7C`. A record
  with a bad CRC is dropped before its type is read (P-F18, P-F30, P-F32). Page:
  [transport](control-panel/transport.md).
- **Supported (static; demonstrated in emulator):** the input record (type 1). It holds:
  - 37 button bits, named from the application's test-mode labels (BACK … STEP 16);
  - 16 pads, each sent as the highest and the lowest reading since the last record;
  - three 10-bit volumes (DSF DRIVE, MASTER, DSF HIGHPASS; two arrive inverted);
  - a touch x/y pair;
  - seven encoder counters, one with a push switch;
  - a hard-mute status bit.

  PANELCOM2's report builder writes all 85 fields the application reads, at the same offsets
  (P-F06–P-F13). In the emulator, injected records reached exactly the predicted buttons, pads,
  volumes and encoders. Records shifted by one field reached the neighbouring control, and
  bad-CRC records were rejected (P-F36–P-F39). Page:
  [input record](control-panel/input-record.md).
- **Supported (static; demonstrated in emulator):** the output frame (type 2). Byte 0 is
  always 2. It carries:
  - 32 RGB LEDs (16 step keys, 16 pads; which is which is *likely*);
  - 35 single-LED bits and 18 second bits;
  - three status bits and a 1–4 level byte;
  - `0xAA` at `0x77`.

  The application never sends a byte 0 that would latch the panel MCU into update mode
  (P-F25–P-F28). In the emulator, HOLD, MODE and TRACK changed exactly their predicted bits;
  TRACK's change was predicted blind. PLAY and STEP 1 did the same, first with a disclosed
  dispatch stub (P-F40–P-F50), then without it, through the audio thread, with the audio start
  moved before the UI build (P-F94, *likely*, not loop-reviewed). Page: [output frame](control-panel/output-frame.md).
- **Supported (static) only:** the two panel MCUs (M16C/60).
  - PANELCOM2 scans a 4 × 9 key matrix, the pad, volume and touch A/D and the encoders. It
    builds every input record, and passes every application frame untouched to PANELCOM1.
  - Any frame with byte 0 ≥ `0xF0` latches PANELCOM2 into update mode until reset.
  - PANELCOM1 adds three buttons and the hard-mute echo through the inter-MCU link, and
    unpacks the LED frame into its port drivers (P-F11–P-F24, P-F29).
  - The MCUs were not emulated, and their wiring to each other is matched in code only
    (*likely*). Page: [panel MCUs](control-panel/panel-mcus.md).
- **Supported (static):** `/dev/ttymxc1` is only a test-mode serial loopback test;
  `/dev/din_midi` carries only MIDI realtime output; `/dev/cdc_spi2.0` is not a panel path (on a
  unit it turned out to be the **touch strip**, P-F62); input
  bytes `0x78`–`0x7B` are CRC input only (P-F05, P-F51–P-F55). Page:
  [other channels](control-panel/other-channels.md).
- **Not done:**
  - which physical LED each output index lights (most indices; not checked on a unit either);
  - pad and DSF-ACTIVE output in the emulator (gated by calibration data and the audio engine);
  - stub-free PLAY/STEP output with the UI built first (done with an early audio start instead, P-F94, emulated);
  - emulating the MCUs.
- **Physical-unit (one 1.60 unit, 2026-12-15, P-F56–P-F65):** 333 records/s in and 66 frames/s
  out; PLAY, STOP, PAD 1–4, encoders 1–6 (1 count per detent, clockwise = +1), the push encoder
  and MASTER (0–1023, not inverted) where predicted; untouched pads read small values, not
  `0xFFFF`; `0x2C`/`0x2E` idle near 0 and are not the strip; the touch strip is on
  `/dev/cdc_spi2.0` as 4-byte messages. Page: [real unit](control-panel/real-unit.md).
- **Physical-unit (2026-12-16, P-F80–P-F82):** `0x2C`/`0x2E` are the **touchscreen**; k4 and k24 are never set by 1.60
  and k25 is the USB/media indicator; SHIFT+STEP 1 toggled the step like a plain press. Page:
  [input-injection.md](input-injection.md).
  Encoder/decoder:
  [tools/panel/](../tools/panel/README.md). Open questions:
  [open-questions.md → Control panel](open-questions.md#control-panel).
- **Physical-unit (2026-12-16, P-F84–P-F92):** with the application frozen, every RGB and single LED followed our own
  output frames; second bits dim the button LEDs; the red WAKE UP LED is k24, which 1.60 never sets; `0x66` is echoed as input
  `0x3E` b0; `0x6E` had no visible effect; the touch strip reports in USER mode too, with no release message seen.
  Page: [own-frames.md](control-panel/own-frames.md).

## Changing the running application (1.60, physical unit)

Pages: [ramwrite.md](ramwrite.md), [input-injection.md](input-injection.md), [screen-capture.md](screen-capture.md).
Findings `P-F74`–`P-F82` in the
[control-panel findings ledger](../research-notes/P-control-panel/findings-ledger.md). Tools: [tools/ramwrite/](../tools/ramwrite/README.md).

- **Shown on a physical unit:** writing one double into the ClockManager's pending-tempo cell through `/proc/<pid>/mem`
  (no ptrace) sets the project tempo. The screen followed, and while playing the change landed mid-bar with no jump and no
  audible glitch (P-F74, P-F75). Switching 100/200 BPM at every bar-1 wrap kept exact bar lengths; the first step
  after a switch was part old and part new tempo, and the owner heard 100 → 200 as slightly jittery (P-F77).
- **Shown on a physical unit:** a one-instruction code patch (`0x1e2430`, `mov r2, r5` → `mov r2, #0`) turned the step-key
  playhead from grey to magenta. Reverting it restored grey. No stale instruction was seen on apply or on revert, and the file on the
  unit was not modified (P-F76).
- **Shown on a physical unit (2026-12-16):** a one-word hook (`0x56dcc4`) and a 248-byte trampoline let a computer press
  buttons, turn encoders, move knobs, hit pads and **tap the touchscreen** while the real panel keeps working: 333 records/s
  through the hook, 2 ms from a write to its use, 7–19 ms from a press to the LED change, about 25 install/revert cycles with
  no crash (P-F78). The same bytes behave like real records in the emulator (P-F79). Record fields `0x2C`/`0x2E` are the
  touchscreen, mapped to pixels by constants read from the live object (P-F80). The screen can be copied as a PNG in about
  0.35 s by reading `/dev/fb0` (800 × 480 RGB565, single buffered). Together these let an agent drive and watch a unit with
  nobody at it ([NETDBG.md → Driving a unit hands-off](upd-agent-guide/NETDBG.md#driving-a-unit-hands-off)).

## What was NOT achieved (so no one over-reads the above)

- No authentic hardware boot, no real audio/DSP, no broad instrument usability.
- No recovered application source and no replacement OS. Modified update
  packages are accepted, installed and booted **in emulation only**
  ([upd-agent-guide](upd-agent-guide/README.md)); none has been installed on a
  physical unit. No recovery or rollback proof.
- On a physical unit, no custom or modified image was ever flashed. The physical
  record is the owner's report that a unit on OS 1.5 booted and played normally
  and ran custom drawing code from a hot-plugged USB autoexec (U-F100 in the
  guide's [EVIDENCE.md](upd-agent-guide/EVIDENCE.md)); and, from 2026-12-15,
  RAM-only work on one 1.60 unit through the netdbg stick (root SSH, panel and LED
  capture, Pro DJ Link, tempo and code changes in RAM, synthetic input, a
  read-only survey), all undone by a power cycle. The application did not crash
  in that work; if it does, its own fault handler rewrites a NAND crash-dump
  partition ([NETDBG.md → Safety](upd-agent-guide/NETDBG.md#safety)). See
  [Changing the running application](#changing-the-running-application-160-physical-unit).
- No effect model was compared with audio from a physical unit; the models
  match the emulated 1.60 routines only.

## Reusable methods (the transferable part)

Version-and-hash-bound evidence; conservative partial struct layouts; strict
typed trace comparison; raw-receipt correlation; independent supervision/cleanup
of emulator runs; separating emulator/harness failures from application
behaviour. The Ghidra scripts and the contract/trace helpers in
[`tools/`](../tools/) encode some of this.
