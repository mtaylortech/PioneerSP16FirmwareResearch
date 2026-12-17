# Control panel protocol in firmware 1.60

How the TORAIZ SP-16 application talks to its control panel: which device and system calls carry
the traffic, what every byte of an input record means (37 buttons, 16 pads, 7 encoders, 3 volume
controls, a touch input and a hard-mute line), what every byte of the frame the application sends
back means (32 RGB LEDs and 35 single LEDs), and what the two panel microcontrollers do in between.
Someone who wants to read the panel from their own code on the unit, drive its LEDs, or emulate
the panel for the stock application should be able to do it from these pages and
[`tools/panel/`](../../tools/panel/README.md).

**Scope: firmware 1.60 only.** Application addresses are virtual addresses in the 1.60
`EP085_Main_R` (12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`).
Panel-MCU addresses are addresses in the flat images of the 1.60 `PANELCOM1.mot`
(SHA-256 `36c8fab3b59bde8aebd27ae53d8bedba30a6e30b86fe04bd32ee78b7ee4da65e`) and `PANELCOM2.mot`
(SHA-256 `b69add11e83a6d51d008856bf0e24edd3820a0c1651b0ce2070eb7cf977c7546`), both shipped inside
`TORAIZSP16_ver160.UPD`. Every address is wrong for every other version. No firmware bytes, no
disassembly listings and no decompiled code are reproduced here; see
[firmware-reference.md](../firmware-reference.md) for where to get the firmware and
[DISCLAIMER.md](../../DISCLAIMER.md) before using anything.

> **Most of these pages were not tried on a physical SP-16.** Almost every claim is either read
> from the code (static) or observed by running the unchanged 1.60 application in a user-mode
> emulator with a simulated panel. An emulator result is not hardware behaviour. The panel MCUs
> were never emulated at all. **The exception is [real-unit.md](real-unit.md)**: on 2026-12-15 the
> input side was recorded from one physical 1.60 unit (findings P-F56–P-F65, scope
> *physical-unit*). It confirms the record rate, PLAY/STOP, pads 1–4, the encoders and MASTER,
> corrects the idle values of the pads and of `0x2C`/`0x2E`, and finds the **touch strip** on its
> own device, `/dev/cdc_spi2.0`. The output side (LEDs) was recorded later the same day (P-F66–P-F73). On 2026-12-16
> the unit was driven by a computer through a RAM-only input hook ([input-injection.md](../input-injection.md),
> P-F78–P-F82), which showed that `0x2C`/`0x2E` are the **touchscreen**.

## How to use these pages

- Start with [transport.md](transport.md): the device node, the driver, the system calls, the
  CRC, and how often frames move. Then read [input-record.md](input-record.md) (panel to app)
  and [output-frame.md](output-frame.md) (app to panel). [panel-mcus.md](panel-mcus.md) explains
  the two microcontrollers that sit behind the device node, including the command bytes that put
  them into **update mode** (read that section before sending anything).
- [other-channels.md](other-channels.md) closes off the other devices the application opens and
  shows that none carries panel data. [emulation.md](emulation.md) describes how the emulated
  checks were made, what was stubbed, and what they do and do not prove.
- [`tools/panel/panel_frames.py`](../../tools/panel/panel_frames.py) encodes and decodes both
  frame types (standard library only, with unit tests). [`data/input-map.tsv`](data/input-map.tsv)
  and [`data/output-map.tsv`](data/output-map.tsv) are the field maps in machine-readable form.
  [`symbols/panel-functions-1.60.csv`](../../symbols/panel-functions-1.60.csv) lists every
  function and table address used, for the application and both MCUs.
- **Finding IDs.** Every claim carries a control-panel finding ID `P-F01`…`P-F94`. P-F56–P-F94 were added after the research loop, mostly
  from one physical unit: input P-F56–P-F65 and output P-F66–P-F73 ([real-unit.md](real-unit.md)), RAM
  writes P-F74–P-F77 ([ramwrite.md](../ramwrite.md)) and synthetic input P-F78–P-F81
  ([input-injection.md](../input-injection.md)). P-F79 is an emulator check, and P-F82 (the output LEDs
  never seen to change) is largely static; P-F83 (pads 6–16) is from the injector. The ledger gives each finding's scope.
  [own-frames.md](own-frames.md) (2026-12-16) drives the LEDs with our own frames on a unit, identifies the WAKE UP
  LED as k24 and reads the touch strip in USER mode: P-F84–P-F92 (P-F84–P-F86 static). P-F93 (static) explains the
  emulator's PLAY/STEP stubs, and P-F94 (emulated) runs PLAY/STEP without them. The IDs refer to
  the scrubbed research ledger
  [research-notes/P-control-panel/findings-ledger.md](../../research-notes/P-control-panel/findings-ledger.md),
  which gives each finding's scope, the evidence and how it was checked. Hypotheses are `P-H00`…`P-H17`
  ([hypotheses.md](../../research-notes/P-control-panel/hypotheses.md)).

### Labels

| Label | Meaning |
|---|---|
| **confirmed (static)** | Read from the code, with the search method tested against planted errors, and re-checked by an independent reviewer. Not run. |
| **confirmed (emulated)** | Observed with the unchanged 1.60 application running under Qiling/Unicorn with a simulated panel, re-run by an independent reviewer. Not hardware. |
| **confirmed (emulated, stubbed)** | As above, but only with a disclosed emulator stub in place (see [emulation.md](emulation.md#the-dispatch-stubs)). |
| **likely** | Strong evidence, not checked to the standard above. |
| **guess** | Plausible, little evidence. |

Unlabelled statements in a table row take the label of the findings cited on that row. Control
names (PLAY, STEP 1, MASTER, …) are the application's own **test-mode screen labels**; that they
are the same as the printed legends on the panel is a **guess**, though an obvious one for most.

## Status

| Page | What it covers | Status | Findings |
|---|---|---|---|
| [transport.md](transport.md) | `/dev/subucom_spi0.1`, the `subucom_spi` driver, the setup and timer ioctls, `read()` for input, `SUBUCOM_IOC_MESSAGE(1)` for output, CRC-16/X-25, send cadence | **Confirmed** static and emulated | P-F01–P-F05, P-F18, P-F30–P-F34 |
| [input-record.md](input-record.md) | All 128 bytes of the type-1 record: every button bit with its name, pad max/min values, volumes with the `1023 − v` inversion, touch, seven encoders, hard-mute, unused bytes; the converter, the walker and the input interceptors; the PANELCOM2 scan source of every field | **Confirmed**: layout static and emulated, names static | P-F06–P-F13, P-F21, P-F35–P-F39, P-F51, P-F52 |
| [output-frame.md](output-frame.md) | All 128 bytes of the type-2 frame: 32 RGB LEDs, 35 single LEDs and 18 second bits with their provider classes, bytes `0x66`–`0x6E`, `0xAA` at `0x77`; how the frame is built; which UI actions change which bits | **Confirmed**: layout static, five triggers emulated; physical LED per index **confirmed on one unit** for most indices ([real-unit.md](real-unit.md#output-frames-on-the-unit)) | P-F25–P-F29, P-F40–P-F50, P-F66–P-F73, P-F94 |
| [panel-mcus.md](panel-mcus.md) | PANELCOM2 (the MCU behind the device node) and PANELCOM1: report fill, scan sources, incoming-frame dispatch, the update-mode latch, the inter-MCU link, the start-up light show | **Confirmed (static)** at code level; physical wiring *likely*; MCUs never emulated | P-F11–P-F24, P-F29 |
| [other-channels.md](other-channels.md) | `/dev/cdc_spi2.0` (the **touch strip**, physical-unit), `gpiodrv`, `/dev/ttymxc1`, `/dev/din_midi`, input bytes `0x78`–`0x7B` | **Confirmed (static)**: none carries panel records; the strip channel identified on a unit | P-F05, P-F24, P-F51–P-F55, P-F62, P-F65 |
| [../input-injection.md](../input-injection.md) | Synthetic input on a running unit: the hook at `0x56dcc4`, the trampoline, its bytes and guards, timings, the emulator equivalence check, and the touchscreen mapping of `0x2C`/`0x2E` | **Physical-unit** (one unit) and emulated | P-F78–P-F82 |
| [own-frames.md](own-frames.md) | Our own output frames on a unit with the application frozen: how it is stopped safely, the update-mode latch, what PANELCOM1 does with `0x66`–`0x68` and `0x6E`, the `0x66` echo, the whole panel following our frame, second bit = dim, WAKE UP = k24, the touch strip in USER mode | **Physical-unit** (one unit) and static | P-F84–P-F92 |
| [real-unit.md](real-unit.md) | What one physical 1.60 unit did: record and frame rates, PLAY/STOP, pads, encoders (1 count per detent, clockwise = +1), MAIN OUT, DRIVE, HIGH PASS CUTOFF, idle values, the touch strip on `/dev/cdc_spi2.0`, and the **output side**: the idle frame, RGB order, and which LED each index lights for most indices | **Physical-unit** (one unit; input and output) | P-F56–P-F73 |
| [emulation.md](emulation.md) | The emulator harness, the simulated panel, the checks against planted errors, the dispatch stubs, and the limits | Method page | P-F31–P-F50, P-F93, P-F94 |

## How the panel works in 1.60 (overview)

- **One device node.** The application opens `/dev/subucom_spi0.1` (SPI bus 0, chip select 1),
  served by Pioneer's GPL `subucom_spi` driver. It never opens `/dev/subucom_spi0.0`
  (P-F01, P-F24).
- **Fixed 128-byte frames both ways.** Input arrives through `read()`, 128 bytes at a time.
  Output leaves through one `ioctl(fd, 0x40107000, …)` (`SUBUCOM_IOC_MESSAGE(1)`) that points the
  driver at a 128-byte buffer. The application never calls `write()` on the panel (P-F01–P-F04).
- **CRC-16/X-25** (reflected polynomial `0x8408`, init `0xFFFF`, final XOR `0xFFFF`) over bytes
  `0x00`–`0x7B`, stored little-endian at `0x7C`, in both directions. A record with a bad CRC is
  dropped before its type is looked at (P-F18, P-F30, P-F32).
- **Byte 0 is the type.** The application acts only on input type 1 and only ever sends type 2
  (P-F13, P-F26). The panel MCU treats any byte 0 of `0xF0` or more as a command that switches it
  into update mode until power-off ([panel-mcus.md](panel-mcus.md#update-mode-latch)).
- **Input (type 1)**: 37 button bits, 16 pads as a maximum and a minimum reading each, three
  10-bit volume controls (DSF DRIVE, MASTER, DSF HIGHPASS), a touch x/y pair, seven 16-bit encoder
  counters (one with a push switch) and a hard-mute status bit. Multi-byte values travel high
  byte first (P-F06–P-F11).
- **Output (type 2)**: 32 RGB triplets (16 pads, 16 step keys), 35 on/off bits for single LEDs,
  18 "second" bits, three status bits, a 1–4 level byte, and `0xAA` at `0x77` (P-F27).
- **Two MCUs.** PANELCOM2 scans most of the panel, builds each input record and passes every
  output frame, untouched, to PANELCOM1 over a second serial link. PANELCOM1 scans three more
  buttons, sends them (and an echo of output byte `0x66`) back through PANELCOM2, and is the one
  that unpacks the LED frame into its port drivers (P-F11–P-F24).
- **In the emulator** the stock application accepts records built to this layout, routes each
  button, pad, volume and encoder field to the predicted control, and answers HOLD, MODE, TRACK,
  PLAY and STEP 1 with exactly the predicted output bits (P-F31–P-F50).

## How it was established

An automated research loop worked through 18 hypotheses (P-H00–P-H17) in 21 cycles between
12 and 14 December 2026. Each cycle tested one hypothesis against success criteria written before
the test, each claim criterion had a deliberately failing case (a planted error the method had to
catch), and only results that an independent reviewer re-ran and marked confirmed became findings.
Inventory cycles (maps and lists) skipped the reviewer and were re-checked by the claim cycles
that used them. Four cycles ended inconclusive: two were tooling stops, one a budget stop, and
one a partial result that the next cycle completed. The per-cycle notes are not published; their
conclusions and refuted alternatives are in the [findings ledger](../../research-notes/P-control-panel/findings-ledger.md)
and the [hypothesis table](../../research-notes/P-control-panel/hypotheses.md). The method is the
same as the effects and sequencer research
([methods/worker-critic-research-loop.md](../../research-notes/methods/worker-critic-research-loop.md)).

Static work used `llvm-objdump`/capstone and Ghidra on the application, and Ghidra 12.1.4
(language `M16C/60:LE:16:default`) on the MCU images converted from S-records to flat 1 MiB
images. The emulated work used Qiling 1.4.6 on Unicorn 2.1.4 with the reference harness in
[`emulation/app/`](../../emulation/app/README.md), extended with a simulated panel; the scripts
are in [`tools/panel/verify/`](../../tools/panel/verify/README.md).

An earlier static draft of this protocol (12 December 2026) was re-checked from scratch by the
loop. Its corrections are noted where they apply; the main ones: the output marker is `0xAA` at
**`0x77`** (not `0x7F`), output byte `0x68` does not follow `0x67`, the `0x3F`–`0x5E` input block
**is** used (it gates pad presses), and several data addresses had been given as file offsets
instead of virtual addresses.

## Open questions

| ID / topic | Question | Where it stopped |
|---|---|---|
| Physical names | Which physical LED is each RGB index and single-LED index; is the test-mode label of each button its printed legend | Index → provider class is known (likely); five indices were tied to behaviour in the emulator. On a unit, PLAY, STOP, PAD 1–4, the six encoders and MASTER matched their labels (P-F59–P-F61); the LEDs still need the output frame captured on hardware |
| P-H12 | Emulate the two M16C MCUs, so the code-level claims P-F11–P-F24 become emulated ones | Deferred: large |
| Stub-free PLAY/STEP | Who sets the two `AsyncTaskBox` thread-id words that the emulator leaves at 0 | **Answered (static, P-F93):** the audio thread (*likely*) binds both boxes to itself in `processBlock`, in the normal running states, and runs the queued tasks there. **Run without the stubs (P-F94, *likely*: emulated with the audio start moved before the UI and a Qiling futex fix, not loop-reviewed):** PLAY and STEP 1 go through the audio thread and match P-H17's predictions ([emulation.md](emulation.md#the-dispatch-stubs)) |
| Pads, button 15 output | Pad colours and the DSF ACTIVE LED never changed in the emulator | Pads: gated by the missing pad-calibration file; button 15: state written only by the audio callback ([output-frame.md](output-frame.md#output-gates-for-the-silent-controls)) |
| MCU CRC | Do the MCUs' hardware CRC units compute exactly X-25 | Code-level parts agree; the polynomial is a property of the CRC unit, not of the code (likely) |
| `0x05` bit 6 | USB STOP is written by both PANELCOM1's link and PANELCOM2's own key scan; which wins at run time | Open |
| Output `0x66` | The class of the UI element behind output byte `0x66` (hard mute is a guess) | Open |
| Timing | Panel XREADY cadence, pad scan rate, debounce times on a real unit | Record rate measured: 333/s in, 66/s out (P-F56). Pad scan and debounce not measured |
| `0x2C`/`0x2E` | What drives `UITouchPanel` on this model, now that the strip is known to be elsewhere | **Answered:** the LCD touchscreen, with the pixel mapping read from the live object (P-F80, [input-injection.md](../input-injection.md#5-the-touchscreen)) |
| SHIFT+STEP, SHIFT+PATTERN | What SHIFT+STEP 1 does beyond toggling the step, and what SHIFT+PATTERN mode is for | Observations only (P-F72, P-F81) |
