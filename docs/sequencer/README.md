# Sequencer in firmware 1.60

How the TORAIZ SP-16 application times, stores and plays steps: the clock and the transport,
the step time, swing and nudge, the tempo, the step record and its parameter locks, the trigger
types, patterns, scenes and the arrangement, and how a dispatched step becomes sound. Each topic
has its own page with the laws in plain words and formulas, the object layouts, the 1.60
addresses, the edge cases and the evidence. Most pages come with a pure-Python model. Someone who
wants to reimplement or study the SP-16 sequencer should be able to rebuild its timing from these
pages and models alone.

**Scope: firmware 1.60 only.** Every address is a virtual address in the 1.60 `EP085_Main_R`
(12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`).
Every address is wrong for every other version. A few facts carried over from earlier 1.50 work
are marked **[1.50]**. No firmware bytes, no disassembly and no decompiled listings are
reproduced here. Read [DISCLAIMER.md](../../DISCLAIMER.md) first.

## How to use these pages

- Start with [clock-and-transport.md](clock-and-transport.md): the objects, the per-block clock,
  the loop wrap, how steps are selected in a block, and the order of work inside
  `Sequencer::processBlock`. Then read
  [step-timing-and-swing.md](step-timing-and-swing.md), which turns that into an exact time and
  sample offset for every step.
- Each topic page has the same sections: summary, where it sits, the law(s), data and object
  layout, 1.60 addresses, quirks and edge cases, validation evidence, unknowns and the model file.
- The models are in [tools/seq/](../../tools/seq/). They are plain Python with no dependencies
  beyond the standard library. The verification scripts that compared them with the 1.60 code are
  kept for reference in [tools/seq/verify/](../../tools/seq/verify/); they need your own copy of the
  1.60 application to run.
- **Labels.** **confirmed** = shown in the code and checked (for laws: bit-exact in emulation, see
  [below](#how-the-sequencer-was-validated)); **likely** = strong evidence, not proven; **guess** =
  plausible. Unlabelled statements on these pages are confirmed. Some findings are confirmed only
  for the code (**confirmed code**) or only within a stated domain; the pages say so.
- **Finding IDs.** Every claim carries a sequencer finding ID `S-F0xx`. The IDs refer to the scrubbed research
  ledger [research-notes/S-sequencer/findings-ledger.md](../../research-notes/S-sequencer/findings-ledger.md),
  which records the evidence and how it was checked. `E-F###` is finding F### of the effects
  research ([effects findings ledger](../../research-notes/F-effects/findings-ledger.md), pages in
  [docs/effects/](../effects/README.md)). `R###` are inherited **[1.50]** facts. Open questions have
  `S-H0xx` IDs ([below](#open-questions)).
- **Refuted hypotheses.** Most first guesses were "refuted in part": a starting assumption turned
  out partly wrong and was corrected. The pages describe what **is** true and name the corrected
  assumption once.
- **"Bit-exact"** always means **bit-exact to the 1.60 routines run in a single-function
  emulator**. Nothing here was measured on a physical SP-16.

## Status

| Page | What it covers | Status and confidence | Findings |
|---|---|---|---|
| [clock-and-transport.md](clock-and-transport.md) | The `Sequencer` object (0x1890 bytes, 9 interfaces), play state, the accumulated quarter-note clock, the 18 play heads and the loop wrap, the 3-step candidate window and in-block test, the order inside `processBlock` | **Reconstructed**; clock model bit-exact for internal sync and 64-sample blocks. Play-state value names and the 24-ppqn MIDI tick role *likely* | S-F001–S-F011 |
| [step-timing-and-swing.md](step-timing-and-swing.md) | Step time = index × 0.25 QN (+ nudge + swing), the swing triangle, the per-project swing amount 0…100, the pattern length 4…64, the exact sample offset of every dispatch, swing on retrigger repeats | **Reconstructed**; dispatch model bit-exact on 11,845 + 3,233 events, 9,501 + 2,892 with swing | S-F012–S-F020 |
| [nudge.md](nudge.md) | Per-step nudge (lock 10) and per-track default nudge (`SequencerData` `offset`, −47…+47 × 1/192 QN), which one wins, when a nudged step is lost, and the absence of per-track length, scale or polymeter | **Reconstructed**; bit-exact. That the track default is per scene is *likely* | S-F021–S-F025 |
| [tempo.md](tempo.md) | One project tempo (`projectBpm`), the clamped pending setter, encoder, tap, audio-input BPM, nudge, scene and section BPM, and which tempo each consumer sees | **Confirmed for internal sync**; mid-play changes bit-exact. External sync (MIDI clock, Pro DJ Link) known by addresses only | S-F026–S-F031 |
| [stepdata-and-locks.md](stepdata-and-locks.md) | The 152-byte step record, the lock-word packing and its five writer/reader families, the step matrix in memory and in the file, and what each lock slot means per track type | **Reconstructed** for storage and the receiver layer; bit-exact. What happens to a locked value after the step is in progress (S-H012) | S-F032–S-F040 |
| [trigger-types.md](trigger-types.md) | Trigger types 15 FULL, 11 HALF, 8 PARAM, 0 RELEASE, and 9, 10, 12: who tests them, how, and what each does | **Confirmed at the receiver layer**, bit-exact. The names of types 9 and 12 are a *guess*; only 15, 8 and 0 are produced by 1.60 code | S-F041–S-F043 |
| [patterns-scenes-arrangement.md](patterns-scenes-arrangement.md) | 16 scenes × 16 patterns, the quantised switch, the reset to step 0 (and the double step 0), the arrangement sections and their advance | **Confirmed**; switch path and arrangement advance bit-exact | S-F044–S-F048 |
| [voice-triggering.md](voice-triggering.md) | From a dispatched step to sound: one voice per track, the 44-sample hand-over, HALF and RELEASE rules, several triggers in one block; plus a note on the lock work in progress (S-H012) | **Confirmed** in a stated domain, bit-exact through the real player code | S-F049–S-F051 |
| [locks-and-midi-clock.md](locks-and-midi-clock.md) | When a parameter lock ends; following incoming MIDI Clock/Start/Continue/Stop/SPP; the tempo value under MIDI clock; what the unit sends as clock master | **Shown on a physical 1.60 unit** (DIN MIDI); the per-receiver lock rules beyond track volume are *likely* | S-F052–S-F056 |

## How the sequencer works in 1.60 (overview)

- **Where it runs.** The sequencer is ordinary ARM code inside `EP085_Main_R`, on the audio thread,
  inside the same JUCE ALSA callback as the effects (E-F012, E-F013). Blocks are 64 samples at
  44,100 Hz (E-F014).
- **Three objects keep time.** A `ClockManager` holds the tempo, a `PlayHeadManager` advances the
  play position, and the `Sequencer` owns the play state and decides which steps fire. All three run
  once per callback, in that order, in the audio system's pre-processing chain (S-F005, S-F007).
- **The clock is a quarter-note accumulator.** Each block adds 64 × bps, with bps from the tempo
  clamped to 60…220 BPM. The loop wrap is an `fmod` by the pattern length (S-F008, S-F009).
- **A step's time is its index × 0.25 QN**, plus a nudge in 1/192 QN and a swing offset. There is one
  step count per pattern (4…64), shared by all 16 tracks; there is no per-track length, scale or
  polymeter (S-F012, S-F016, S-F024).
- **Each block tests at most three steps per track** around the play head, then fires those whose time
  falls inside the block, at sample offset clamp(trunc(64·Δ/L), 0, 63) (S-F010, S-F015).
- **Swing is per project** (0…100, default 0) and delays the odd 16ths by up to one third of a 16th
  (S-F013, S-F017, S-F018).
- **The tempo is one per project** (`projectBpm`). Every input goes through one clamped setter; a change
  takes effect in the next block without a position jump (S-F026–S-F029).
- **A dispatched step** goes to the track's receivers with its sample offset and trigger type
  (E-F193). On a sample track, a FULL step is heard 44 samples after that offset (S-F050).
- **Scenes own patterns.** A pattern or scene change is released at the next quantise point and always
  restarts at step 0 (S-F044, S-F046, S-F047).

## How the sequencer was validated

The laws were found by static analysis and then tested against the real 1.60 machine code run in an
emulator. Each research cycle tested one hypothesis in two separate passes: a **worker** pass and an
independent **review** pass. The process is described in
[research-notes/methods/worker-critic-research-loop.md](../../research-notes/methods/worker-critic-research-loop.md);
the effects research used the same method.

- **Success criteria first.** Each cycle wrote down its success criteria and a verdict rule before any
  test was run, and tested at least one alternative explanation explicitly.
- **Static analysis.** RTTI recovery (typeinfo and vtables), instruction reads with a disassembler, and
  the Ghidra decompiler. Each verification script asserts the instruction text at every site it cites
  (for example 137 assertions for the step time, 85 for swing), so a claim about an address fails
  loudly if the address is wrong.
- **Emulator.** A single-function unicorn emulator loads the main executable's segments at their 1.60
  addresses, with their permissions. The device's own 1.60 `libm.so.6` and `libgcc_s.so.1` are mapped
  and relocated. Every other import is either served by a listed stub (heap, `memcpy`/`memset` and
  similar, the pthread calls of JUCE's critical section, static-guard helpers) or **traps by name**, so
  nothing unexpected runs silently. Library data copied at load time is poisoned, so any use aborts.
  Reads of `.bss` that nothing wrote are recorded. The floating-point unit runs round-to-nearest with
  flush-to-zero and default-NaN off, as on the device (E-F204).
- **Real objects, real order.** The clock objects, the `Sequencer`, the `Swing` object and the step
  records are built with their real 1.60 constructors. The `ClockManager`, `PlayHeadManager` and
  `Sequencer` run inside the real pre `ProcessorChain`, block after block. Collaborators that are not
  under test are **stand-ins**: small objects whose vtable slots run recorded Python functions, with every
  other slot trapping as "unmodelled" if called. The stand-ins sit at the edges (for example the track
  receivers that record each dispatch, or the logger); every stand-in is listed in the cycle's record, and the pages say when one sits on a value path.
- **Comparison.** The models are pure Python and read no emulator state; they are driven only by the
  same schedule (tempo, pattern, transport, setter calls). The real code and the model are compared on
  **every dispatch event** (block, track, step, trigger type, sample offset) in order, on every block's
  play-head range, on every candidate list and step-time double, and on object fields. Values are
  compared as exact IEEE doubles: bit-exact or a mismatch. Across the topics this covers tens of
  thousands of dispatch events at integer and non-integer tempos (60.5, 93.7, 133.33, 219.9 BPM),
  pattern lengths from 4 to 64 steps, mid-play changes of tempo, swing, nudge and length, and the limits
  of every range.
- **Review.** The review pass re-ran every verification script and reproduced its recorded report hash
  byte for byte. It read the cited code independently, wrote its **own** predictors (not the worker's
  models) for the clock, the step window and the nudge rule, and added cases of its own. Only claims the
  review marked confirmed entered the findings ledger; the review's section of each cycle log is checked
  to be append-only. Where the two passes disagreed, one rebuttal round was run.

What this **shows**: for the tested settings, the documented laws and the models reproduce exactly what
the 1.60 code computes, given the same object state. It also confirms the object layouts the code reads
and writes.

What it does **not** show:

- **Behaviour on a physical SP-16.** Nothing was measured on hardware.
- **Everything around the emulated routines.** Threads, the UI, MIDI and external sync were not emulated.
  Where a page says a UI value is *likely* (for example "one encoder detent = 1"), the widget was not run.
- **Code reached only through computed pointers.** Absence claims ("nothing else writes this") rest on
  whole-binary scans of direct references; a write through a computed address is never fully excluded.
- **Inputs nobody tested.** Each page states its validity domain (most often: internal sync, 64-sample
  blocks, 44,100 Hz).

Emulator caveat: on one macOS host, unicorn could not start because its start-up cache-size query
raised an illegal-instruction fault; a small host-side shim emulates that single host instruction. It
does not touch the emulated ARM code.

## Open questions

Hypotheses still open at the end of this research, in plain words. The topic pages name further
side questions (S-H021 and up) where they arise; those were deferred as outside the core scope.

**In progress**

- **S-H012 — Parameter locks at trigger time.** **Answered on a physical unit: S-F052, S-F053,
  [locks-and-midi-clock.md](locks-and-midi-clock.md).** A step's locks are applied together with its trigger to
  the player, the track mixer unit, the LFO and the effects. The open part is what happens on the
  **next** steps of the track that carry no lock: does the parameter keep the locked value or return
  to the track setting, and by what rule for each receiver? See
  [voice-triggering.md](voice-triggering.md) and [stepdata-and-locks.md](stepdata-and-locks.md).

**Open**

- **S-H013 — Retrigger and realtime input.** How the retrigger (roll) count and rate set the repeat
  times; how pad hits played live are timestamped, de-duplicated and, while recording, quantised onto
  steps.
- **S-H014 — Mute, solo and track types.** What mute and solo actually stop (the trigger, the effects
  trigger or only the output), and what MIDI and the other track types skip.
- **S-H015 — MIDI note output.** How note number, velocity, channel and note length of a MIDI track
  are derived, and when the note-off is sent. **Partly answered on a physical unit (2026-12-16): S-F057, S-F058**
  ([ledger](../../research-notes/S-sequencer/findings-ledger.md), [midi-implementation.md](../midi-implementation.md)).
  - A pad hit sends note 60 on the track's channel with a fixed velocity, and its note-off follows the pad release.
  - A sequenced step of LENGTH 1 or 2 lasts that many 16ths (except before a repeated note, S-H040).
  - Note-offs are sent as `9n nn 00`.
  - Panel STOP sends CC 123 on channels 1–14, then 2 and 1 (`likely` one per track), not on all 16; the FC can fall
    inside that run.
  - Still open: the velocity and note-number laws (velocity setting, note locks, transpose, harmony notes), and
    the half-step-early note-off before a repeated note (S-H040).
- **S-H016 — MIDI clock and transport.** **Answered for DIN MIDI on a physical unit: S-F054–S-F056,
  [locks-and-midi-clock.md](locks-and-midi-clock.md).** Whether the 24-ppqn tick of the play head is the MIDI clock
  output; how incoming clock (and Pro DJ Link) sets tempo and position; Start, Stop, Continue and Song
  Position.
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
  [voice-triggering.md](voice-triggering.md#unknowns) were emulated only for pitch 0
  (Scratch engine), loop off, PPM mode 0, infinite hold, linear curves, no LFO or lock-4 volume,
  sample end never reached, no scene crossfade and stop mode 2 not run. **Partly answered since:**
  the pitch-ratio law and the TIME STRETCH OFF engine (how a sample is read and interpolated at any
  constant pitch, for a fresh voice) are reconstructed in [sample-player/README.md](../sample-player/README.md)
  (A-F003, A-F005–A-F008, A-F011; emulated results reviewed by the worker/critic loop, 2026-12-16). Still open here: the
  other time-stretch engines (`stretchMode`) and what the master-tempo switch changes (H069 on the
  effects side); a voice that follows a voice at another pitch on the same track (the engine's state
  carries over, A-F015, A-F016; for constant-pitch voices it is now modelled bit-exact, A-F018, but not yet
  published, A-H016) and pitch changes during a voice; loop
  playback, reaching the sample end, and reverse (`bReverse`); PPM modes 1 and 2 (also S-H033); stop mode 2; the scene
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

**Deferred**

- **S-H018 — Other writers of the play state and position.** No code outside the `Sequencer` writes its
  play state (+0x23c) or free-running position (+0x268) as far as the scans can see; a typed whole-binary
  analysis would settle it.
- **S-H019 — Unresolved collaborators of the `Sequencer`.** The roles of the last constructor argument
  and of the fields +0x1cc, +0x280, +0x1888 and +0x188c. (+0x1888 is the `HexaTrackAudioSystem`'s task box,
  copied from a global at construction: control-panel P-F93.)
- **S-H020 — Is the sample rate constant?** The clock re-reads 44,100.0 from a `.data` double every block;
  no code was found that writes it, but a computed-address write is not excluded.

## Using and citing

- Licensing is as for the rest of the repository; see [NOTICE.md](../../NOTICE.md). Cite as *SP-16
  firmware research, `docs/sequencer/<page>`, finding S-F0xx, firmware 1.60 (`EP085_Main_R` SHA-256
  `3d1392a6…5464`)*.
- Function addresses with confidence levels:
  [symbols/seq-functions-1.60.csv](../../symbols/seq-functions-1.60.csv).
- Keep every claim bound to the 1.60 addresses and keep the confirmed/likely/guess labels. Do not commit
  firmware bytes, tables copied from firmware data or disassembly listings (see
  [CONTRIBUTING.md](../../CONTRIBUTING.md)).
