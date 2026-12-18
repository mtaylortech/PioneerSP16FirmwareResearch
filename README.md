# TORAIZ SP-16 firmware research

Reverse-engineering notes, tools, and symbols for the **Pioneer DJ TORAIZ
SP-16** sampler. This is an ongoing, independent research project into the
SP-16's firmware and internal architecture. Findings are published here openly,
with confidence labels, as the work progresses.

The research may make future tools, firmware modifications or other
developments possible, but none is guaranteed: there is no committed schedule,
and a complete custom firmware release may never happen. This is research, not
a product. If you find it useful, you can
[support the research](#support-the-research).

> **No Pioneer firmware, keys, or binaries are in this repository.** Firmware is
> referenced by version and SHA-256 only. **Read [DISCLAIMER.md](DISCLAIMER.md)
> before using anything here** — everything is provided as-is, at your own risk,
> and this is not legal advice.

## What this is (and isn't)

It **is**: a verified description of the firmware update format and a portable
decoder; a six-release hash catalog; analyst symbols for the 1.60 application;
an honest, confidence-labelled account of what was and wasn't learned about
boot, UI, "Normalize", and USB/updater behaviour; a working host-side WAV
normalizer; reconstructions of the 1.60 audio engine (all twelve live effects, the shared
`EffectBase` wrapper, the FX processors, the mixer, the buses, the output stage and the
headphone router), with Python models bit-exact to the 1.60 routines run in a
single-function emulator; a reconstruction of the 1.60 sequencer (clock and
transport, step timing, swing and nudge, tempo, step records and parameter
locks, trigger types, patterns and scenes, voice triggering), with Python models
checked against the 1.60 code in the same kind of emulator; the 1.60 control-panel protocol
(every input-record field and output-frame LED bit, and both panel microcontrollers), read from
the code and checked by running the unchanged application in an emulator with a simulated panel;
and reusable methods.

It **isn't**: recovered application source, a replacement OS, or modified
firmware tested on real hardware (custom update packages build and boot in
emulation only; see the [upd guide](docs/upd-agent-guide/README.md)). Most dynamic findings
come from emulation and are labelled as such. Since 2026-12-15, part of the work has
also been checked on one physical 1.60 unit, without flashing: root SSH from a USB stick,
the panel's input and LED traffic, Pro DJ Link, parameter locks and MIDI clock, a tempo
write, a one-word code patch and an input hook in the running application's memory (RAM
only: no firmware was modified or flashed), screen capture and a read-only survey of the
system. Those results are marked as seen on a physical unit (HW / physical), from one
unit.

## Start here

- [docs/findings.md](docs/findings.md) — what was learned, each with a
  confidence label. **Read the labels literally.**
- [docs/firmware-format.md](docs/firmware-format.md) — the `.UPD` format.
- [docs/upd-agent-guide/](docs/upd-agent-guide/README.md) — **building custom 1.60 `.UPD` packages**: container, layout, boot limits, test gates, recovery facts and a hardware-test ladder; tools in [tools/upd/](tools/upd/README.md). Start with its [QUICKSTART](docs/upd-agent-guide/QUICKSTART.md). Accepted and booted in emulation only. Running code on a unit **without flashing** (USB-stick autoexec, seen working on a 1.5 unit and a 1.60 unit): [AUTOEXEC.md](docs/upd-agent-guide/AUTOEXEC.md).
- [docs/upd-agent-guide/NETDBG.md](docs/upd-agent-guide/NETDBG.md) — **root SSH on a running 1.60 unit over its LINK port, from a USB stick, RAM only** (shown on a physical unit, 2026-12-15): how it works, the evidence, safety rules (including the `strace -f` freeze) and a read-only flash-backup recipe. Tool: [tools/netdbg/](tools/netdbg/README.md).
- [docs/system-survey.md](docs/system-survey.md) — **what a running 1.60 unit looks like**, read-only: the U-Boot environment and kernel banks, NAND and eMMC, the kernel configuration, the application's threads, cores and priorities, and the audio device (shown on a physical unit, 2026-12-16).
- [docs/ramwrite.md](docs/ramwrite.md) — **changing the running application's memory** on a unit: the project tempo through the ClockManager's pending cell, bar-synced tempo switching, and a one-word code patch, all in RAM (shown on a physical unit). Tool: [tools/ramwrite/](tools/ramwrite/README.md).
- [docs/input-injection.md](docs/input-injection.md) — **synthetic panel input on a running unit**: a RAM-only hook that lets a computer press buttons, turn encoders, hit pads, move knobs and tap the touchscreen while the real panel keeps working (buttons, encoders and the touchscreen shown on a physical unit; pads and knobs in emulation only). Tool: [tools/inject/](tools/inject/README.md).
- [docs/screen-capture.md](docs/screen-capture.md) — **copying the screen of a running unit to a PNG** in about a third of a second once warm (about 0.7 s cold), read-only. Tool: [tools/screen/](tools/screen/README.md).
- [docs/sequencer/locks-and-midi-clock.md](docs/sequencer/locks-and-midi-clock.md) — **parameter locks and MIDI clock and transport** in the stock 1.60 firmware, from the code and tests on a physical unit.
- [docs/project-format.md](docs/project-format.md) — **the project & sample file format, CONFIRMED** against a real `.prj`: `vltrgzip`+zlib JUCE ValueTree, 31 node types with real field names, plus a working parser ([tools/project/parse_project.py](tools/project/parse_project.py)). The route to reading/editing SP-16 projects on a computer.
- [docs/midi-implementation.md](docs/midi-implementation.md) — **MIDI implementation chart** (send/receive, the 35-CC map, ports/sync), compiled from Pioneer's 1.60 addendum and cross-confirmed against the firmware's `MidiSettingData`/`MidiCc` data.
- [docs/firmware-reference.md](docs/firmware-reference.md) — versions + hashes +
  where to get firmware.
- [docs/hardware.md](docs/hardware.md) — hardware facts, access leads, and risk.
- [docs/storage.md](docs/storage.md) — **how the unit stores and moves files:** NAND vs eMMC, USB storage mode, the eMMC layout and first-boot format, how saving/moving/resume work, and what a failed save looks like (1.50; 1.60 identical).
- [docs/architecture.md](docs/architecture.md) — **application class maps (1.50 & 1.60):** the sequencer, sampler, MIDI/sync and project-file subsystems recovered from the binary, with the MIDI clock/sync path written up in detail. Backed by [symbols/classes-1.50.md](symbols/classes-1.50.md) and [symbols/classes-1.60.md](symbols/classes-1.60.md).
- [docs/effects/](docs/effects/README.md) — **how the 1.60 audio engine and effects work:** a status table of every Insert/Master/Send effect and mixer stage, the [signal flow](docs/effects/signal-flow.md) from track to DAC and headphones, the `EffectBase` wrapper, the FX processors, parameter plumbing and numerics, and one page per effect (Chorus, Flanger, 2-band EQ, multi-mode filter, Insert Delay, Send Delay, Reverb, LoFi, Distortion, Compressor, Phaser, Ducker, shared oscillator), each with a bit-exact Python model in [tools/fx/](tools/fx/README.md) (start with its quickstart).
- [docs/sequencer/](docs/sequencer/README.md) — **how the 1.60 sequencer times, stores and plays steps:** a status table per topic, then one page each on the [clock and transport](docs/sequencer/clock-and-transport.md), [step timing and swing](docs/sequencer/step-timing-and-swing.md), [nudge](docs/sequencer/nudge.md), [tempo](docs/sequencer/tempo.md), [StepData and parameter locks](docs/sequencer/stepdata-and-locks.md), [trigger types](docs/sequencer/trigger-types.md), [patterns, scenes and arrangement](docs/sequencer/patterns-scenes-arrangement.md) and [voice triggering](docs/sequencer/voice-triggering.md), with pure-Python models in [tools/seq/](tools/seq/README.md) (start with its quickstart).
- [docs/sample-player/](docs/sample-player/README.md) — **how the 1.60 sample player pitches a sample (work in progress; emulated results reviewed by the worker/critic loop):** the per-track `PlayerUnit`, its time-stretch manager and three engines, what TIME STRETCH OFF / RESMPL / M.TMP select (read on a unit), the bit-exact pitch-ratio law, and the OFF-mode resampling engine reconstructed bit-exact in emulation and null-tested against recordings from one unit, with a model in [tools/player/](tools/player/README.md).
- [docs/sound-character.md](docs/sound-character.md) — **what shapes the SP-16's sound:** which parts of the tone come from the code (the pitch engine's pitch-down darkening and pitch-up aliasing, gain staging, DRIVE) and which from the hardware (the Dave Smith analog filters, the AKM converters, the analog stages), with what the people who built it have said. An analysis of the findings, with a [PDF copy](docs/sound-character.pdf).
- [docs/control-panel/](docs/control-panel/README.md) — **how the 1.60 app talks to the control panel:** one SPI device (`/dev/subucom_spi0.1`), 128-byte frames with CRC-16/X-25, the [input record](docs/control-panel/input-record.md) (37 named buttons, 16 pads, 7 encoders, 3 volumes, touch), the [output frame](docs/control-panel/output-frame.md) (32 RGB and 35 single LEDs), the [two panel MCUs](docs/control-panel/panel-mcus.md) and their update-mode latch, with an encoder/decoder in [tools/panel/](tools/panel/README.md). Static and emulated, plus the input side recorded on one real 1.60 unit ([real-unit.md](docs/control-panel/real-unit.md)), which also found the **touch strip** on its own device (`/dev/cdc_spi2.0`).
- [docs/subsystems/](docs/subsystems/README.md) — **the parts of the 1.60 app outside the DSP (first map, mostly static):** the five fixed ALSA devices and how graph channels reach the three DACs, the input path, live sampling and resampling, the slice-grid law (emulated), the sample editor and import limits, the JUCE/X11 screen with CSV skins and BDF fonts, the file browser, USB-A/USB-B and MIDI device handling, standby and backlight, one-level undo, and how the DJS-1000 differs.
- [docs/prodjlink.md](docs/prodjlink.md) — **Pro DJ Link on the SP-16:** it follows a CDJ tempo master's tempo from status packets (shown on a unit), ignores mixer and hand-off packets, never takes a player number; the receive path in the 1.60 app, and test tools.
- [docs/version-evolution.md](docs/version-evolution.md) — **what changed between firmware 1.20→1.60**, recovered from the binaries: which classes/features each release added (AS-1 in 1.30, copy/swap/undo in 1.40, live sampling in 1.50), with a per-version address matrix ([symbols/classes-crossversion.csv](symbols/classes-crossversion.csv)).
- [docs/open-questions.md](docs/open-questions.md) — where it stopped and the
  next steps.
- [emulation/](emulation/) — run the original 1.50 kernel and rootfs in stock
  QEMU, and the reference harness for the 1.60 application emulator.

## Layout

```
docs/        findings, firmware format, firmware reference, hardware, storage,
             effects/ (1.60 FX), sequencer/ (1.60 sequencer), control-panel/
             (1.60 panel protocol), sample-player/, subsystems/ (audio I/O,
             sampling, UI, browser, USB/MIDI, power, undo), prodjlink.md, the
             running-unit pages (ramwrite.md, input-injection.md,
             screen-capture.md, system-survey.md), open questions
tools/       decode/ (portable + original decoder), upd/ (custom .UPD builder
             + checks), firmware/ (catalog + Ghidra
             pilot scripts), ghidra/ (1.60 analysis scripts), normalization/
             (host WAV normalizer), contracts/ (ARM32 trace helpers),
             fx/ (pure-Python models of the 1.60 effects and mixer, plus
             verify/, the emulation harness as reference code),
             seq/ (pure-Python models of the 1.60 sequencer, plus verify/,
             its emulation harness as reference code), panel/ (control-panel
             frame encoder/decoder, plus verify/, its emulator scripts as
             reference code), netdbg/ (USB-stick root SSH for a running
             unit, panel recorder, Pro DJ Link tools), ramwrite/, inject/,
             screen/ and midi/ (tools for a running unit), player/ (the
             sample-player model), subsystems/ (the slice-grid check)
emulation/   board/ (runnable 1.50 QEMU board emulator) and app/ (reference
             code for the 1.60 application emulator)
symbols/     inferred labels for EP085_Main_R 1.60 (JSON/CSV), reviewed
             annotations, partial structs, disassembly + pseudocode listings for 256
             functions, FX and sequencer function/address tables
             (fx-functions-1.60.csv, seq-functions-1.60.csv,
             panel-functions-1.60.csv), and a Ghidra
             import script
research-notes/  scrubbed lab notes behind the findings: ~90 experiment
             write-ups by thread, engineering reviews, project history,
             reusable methods, a cross-cutting LESSONS.md, F-effects/
             (the effects findings ledger, hypothesis table and milestone
             review), S-sequencer/ (the sequencer findings ledger) and
             P-control-panel/ (the control-panel findings and hypotheses)
```

## Research notes

[`research-notes/`](research-notes/) holds the raw, scrubbed lab notes behind
the curated docs: what was tried, what held up, and where each thread stopped.
Start with [`research-notes/README.md`](research-notes/README.md) for the
thread-by-thread index and
[`research-notes/LESSONS.md`](research-notes/LESSONS.md) for the transferable
lessons and dead ends. Every note was path- and identity-scrubbed; links to
unpublished evidence are marked as such
([EDIT-LOG](research-notes/EDIT-LOG.md),
[LINK-REWRITE-LOG](research-notes/LINK-REWRITE-LOG.csv)).

## Reproducing the decode (you supply firmware + key)

```sh
pip install cryptography
python3 tools/decode/upd_decrypt.py \
    --key-file aes256.key \
    --input TORAIZSP16.UPD \
    --output sp16-1.60.iso \
    --expected-iso-sha256 6087b00add12936c4fe3964d62c72e61a3c2475c24b95dd1022fd17f87fac4eb
```

The key is **not** included; Pioneer published it in the SP-16 GPL source
release. See [tools/decode/README.md](tools/decode/README.md).

## Contributing to the research

Help is welcome from people with experience in any of these:

- ARM assembly and reverse engineering
- embedded Linux
- C/C++ development
- digital signal processing
- firmware analysis and emulation
- testing, documentation and technical validation

You don't need to program to help. SP-16 owners can contribute by sharing the
project, discussing the findings, reporting device behaviour that others can
reproduce (say which firmware version you run), or putting the project in touch
with people who have the skills above.

[docs/open-questions.md](docs/open-questions.md) lists where each thread stopped,
with suggested next steps. Issues and pull requests are welcome. Before you
contribute, read [CONTRIBUTING.md](CONTRIBUTING.md): above all, never post
firmware, keys, device images or anything derived from them.

## Support the research

This project is independently funded. If you want to support it, you can do so
on Ko-fi: **[ko-fi.com/mtaylortech](https://ko-fi.com/mtaylortech)**.
Contributions help cover the ongoing costs of research tools, development
software, analysis and documentation.

Support is entirely optional. It funds continued investigation; it does not buy
a product, and it does not guarantee any feature, milestone or custom firmware
release. Everything published here stays open whether or not anyone
contributes.

## Licenses

- Code (`tools/`, `emulation/`, `symbols/*.py`, `symbols/*.java`): **MIT** — [LICENSE](LICENSE),
  except `tools/fx/glibc_expf.py`: **LGPL-2.1-or-later** — [LICENSE-LGPL-2.1](LICENSE-LGPL-2.1)
- Docs, label data and the FX and sequencer function tables: **CC BY 4.0** — [LICENSE-docs](LICENSE-docs)
- These cover only the contributors' own work. Pioneer firmware/GPL components
  and the derived disassembly listings are **not** relicensed — see
  [NOTICE.md](NOTICE.md) and [DISCLAIMER.md](DISCLAIMER.md).

## Status

Active, independent research, with no committed schedule. This project is not
affiliated with or endorsed by Pioneer DJ / AlphaTheta. Contributions and forks
are welcome ([CONTRIBUTING.md](CONTRIBUTING.md)).

