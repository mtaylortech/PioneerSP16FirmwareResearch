# Output frame (application to panel, type 2)

Part of [Control panel protocol in firmware 1.60](README.md). Labels and finding IDs are
explained there. Machine-readable version, one row per byte or bit, with the store address in the
application for each: [data/output-map.tsv](data/output-map.tsv).

## Summary

> **On a real unit (2026-12-15).** The layout below was checked on hardware, and most indices now have a physical LED:
> RGB order R, G, B; pad *n* = k(15+*n*); STEP 1 = k0; k0–k3 TRACK/MUTE/SLICE/SCALE; k15–k22 the touch-strip LEDs; BAR,
> REC, SCENE, PATTERN, HOLD, ACTIVE and OVER; the second bit = dim/not active. See
> [real-unit.md](real-unit.md#output-frames-on-the-unit) (P-F66–P-F73). k4, k24 and k25 are explained in P-F82; k24 was later shown to be the red WAKE UP LED (P-F90, [own-frames.md](own-frames.md)). Labels below that say *likely* or unknown
> are the static/emulated state and are kept as they were.

Every frame the 1.60 application sends is 128 bytes and has byte 0 = 2. It carries:

- 32 RGB LEDs at `0x01`–`0x60`, three bytes each;
- 35 single-LED on/off bits at `0x61`–`0x65`;
- 18 "second" bits at `0x69`–`0x6B`, each set only when its LED is on **and** a per-LED flag is set;
- three status bits at `0x66`–`0x68`;
- a level of 1–4 at `0x6E`;
- `0xAA` at `0x77`;
- CRC-16/X-25 of `0x00`–`0x7B`, little-endian, at `0x7C`.

Everything else is 0. The layout is **confirmed (static)** (P-F25–P-F28). The emulator confirmed
it for five controls (P-F42, P-F45, P-F49). Which physical LED each index lights is *likely* only
for a few indices and otherwise unknown: the LEDs are driven by PANELCOM1's port code, which was
not mapped to the panel.

## How the frame is built

The frame sender `0x56d040` runs on `UIThread` (P-F25, P-F26, P-F28):

1. `memset` a 128-byte stack frame to 0 (`0x56d068`).
2. Under the mutex at `UIThread+0x30c`, call the producer: `UIOutputManager` (singleton at
   `[UIThread+0x328]`, vtable `0x932048`), slot 2 = **`0x55f888`** (call at `0x56d094`).
3. The producer stores byte 0 = 2 as its first instruction, unconditionally (`0x55f88c`/`0x55f890`).
   It then asks each registered provider for its LED state through two jump tables: `0x55f908`
   for the single LEDs and `0x55fa30` for the RGB LEDs. It fills `0x66`–`0x6E`, and finally runs
   the output interceptors (`0x55fc44`).
4. Store `0xAA` at `0x77` (`0x56d0c4`).
5. CRC `0x508a08` over `0x00`–`0x7B`, stored little-endian at `0x7C` (`0x56d0e0`).
6. Copy the frame to the send buffer `[UIThread+0xe0]` (`0x56d0e8`) and call `PanelMicon::send`
   (`0x56d100`, its only caller).

Every early exit of the sender skips the send, so the application never sends an all-zero frame.
Nothing in the producer, the interceptors or the sender stores `0xF0` or higher at offset 0, so
the application never puts PANELCOM2 into update mode (P-F26).

**Output interceptors.** The only subclass of `UIOutputInterceptor` is
`RenderAudioViewController::RenderAudioJob` (slot 2 `0x281ef0`). It only **clears** LED
bytes/bits (`0x01`–`0x60`, `0x61`, `0x69`, `0x62`, `0x63` b0–b6, `0x64` b0–b6, `0x65` b1). It never
touches `0x00` or `0x66`–`0x6E` (P-F28). In the emulator the interceptor list stayed empty (P-F41).

## Byte map

| Offset | Content | Findings |
|---|---|---|
| `0x00` | 2, always | P-F26, P-F33 |
| `0x01`–`0x30` | RGB LEDs k16–31, 3 bytes each: `0x01 + 3(k−16)` | P-F27 |
| `0x31`–`0x60` | RGB LEDs k0–15, 3 bytes each: `0x31 + 3k` | P-F27 |
| `0x61`–`0x65` | 35 single-LED on bits (table below) | P-F27 |
| `0x66` b0 | `[mgr+0x1c]→vtbl[2]()`; 1 if that element is missing. PANELCOM1 drives its pin P7.5 from it and echoes it back as input `0x3E` b0 (echo seen on a unit with our own frame, P-F88) | P-F21, P-F27, P-F29, P-F88 |
| `0x67` b0 | `[mgr+0x24]→vtbl[2]()` | P-F27 |
| `0x68` b0 | 0; 1 only if the element `[mgr+0x24]` is missing (it does **not** copy `0x67`) | P-F27 |
| `0x69` | second bits for the LEDs whose on bit is in `0x61` (same bit) | P-F27 |
| `0x6A` | second bits for the LEDs whose on bit is in `0x63` (same bit) | P-F27 |
| `0x6B` | second bits for the LEDs whose on bit is in `0x64` (same bit) | P-F27 |
| `0x6C`–`0x6D` | 0 | P-F27 |
| `0x6E` | the value of setting id `0x2F` (47) if it is 1–4, else 4; 0 if there are no settings; left 0 if `[mgr+0x24]` is missing. PANELCOM1 uses it only for the timing of the dimmed single LEDs (P-F86); no visible effect on a unit (P-F91) | P-F27, P-F86, P-F91 |
| `0x6F`–`0x76` | 0 | P-F27 |
| `0x77` | `0xAA` | P-F03, P-F27, P-F33 |
| `0x78`–`0x7B` | 0 | P-F27 |
| `0x7C`–`0x7D` | CRC-16/X-25 of `0x00`–`0x7B`, little-endian | P-F28, P-F33 |
| `0x7E`–`0x7F` | 0 | P-F27 |

Corrections to the earlier static draft (P-F27): the marker is at **`0x77`**, not `0x7F`;
`0x68` does not follow `0x67`; `0x66`, `0x67` and `0x6E` have the conditions given above.

## RGB LEDs

Each RGB LED is three bytes, written in the order the provider returns them (c0, c1, c2). That
this order is red, green, blue is *likely*: the step colour (69, 6, 0) is an orange-red.

| k | Bytes | Provider | Physical LED |
|---|---|---|---|
| k0–k15 | `0x31 + 3k` | `StepController` (via its current mode strategy) | the 16 step keys, STEP 1 = k0: *likely* (STEP 1 coloured k0 in the emulator, P-F49) |
| k16–k31 | `0x01 + 3(k−16)` | `PadController` (via its pad mode strategy) | the 16 pads, pad 1 = k16: *likely* |

Provider classes come from the registration calls `0x562a24` (single LEDs) and `0x562a5c` (RGB
LEDs). They are *likely* by static map, and the emulator matched the map at run time (P-F40).

Step colours (P-F48, **confirmed (static)**; the closure was made after the colour was seen in the
emulator, not before):

- **Palette.** The step-key palette (`0x1e4adc`) has three sets of 16 colours: A, B and C.
  - Set A is for a normal (FULL) step; its first colour is (69, 6, 0).
  - Set B is for trigger type 11; its first colour is (74, 17, 11).
  - Set C is for trigger type 8; its first colour is (22, 1, 0).
- **Which colour.** The colour index is the track's `colourIndex`, or the current track when that
  is −1.
- **Dimming.** A level from the settings dims the palette: level 1 halves each value, level 2
  divides by 3.
- **Playhead.** The playhead step shows grey (74, 74, 74).
- **The 0x6E link (guess).** Output byte `0x6E` comes from the same setting id `0x2F` (47). That
  it is the panel's LED brightness level is a *guess*.

## Single LEDs

On bit, second bit (= on AND flag) and provider class per single LED k (P-F27; provider
classes *likely*, from the registration map). "Physical" is what the emulator or the code shows
the LED following. Rows without it are unknown.

| k | On bit | Second bit | Provider | What it follows |
|---|---|---|---|---|
| 0 | `0x63` b4 | `0x6A` b4 | `PadController` | flag = `[PadController+0x380]` == 0; TRACK toggles it (P-F44, P-F45) |
| 1 | `0x63` b1 | `0x6A` b1 | `PadController` | |
| 2 | `0x63` b2 | `0x6A` b2 | `PadController` | |
| 3 | `0x63` b3 | `0x6A` b3 | `PadController` | |
| 4 | `0x63` b7 | — | (none registered) | nothing: no provider, so 1.60 never sets it (static, P-F82) |
| 5 | `0x63` b6 | `0x6A` b6 | `TransportController` | on = not `[Sequencer+0x240]` (*likely*) |
| 6 | `0x63` b5 | `0x6A` b5 | `TransportController` | flag = sequencer playing; PLAY sets it (P-F47, P-F49) |
| 7 | `0x64` b4 | `0x6B` b4 | `TransportController` | flag = sequencer not in state 1; PLAY clears it, the second press sets it (P-F49) |
| 8 | `0x64` b6 | `0x6B` b6 | `StepController` | |
| 9 | `0x64` b5 | `0x6B` b5 | `StepController` | |
| 10 | `0x63` b0 | `0x6A` b0 | `RibbonController` | flag = HOLD latch off; HOLD toggles it (P-F40, P-F42) |
| 11 | `0x64` b1 | — | `RibbonController` | MODE cycles k11 → k13 → k14 → k12, one-hot (P-F40, P-F42) |
| 12 | `0x64` b0 | — | `RibbonController` | as k11 |
| 13 | `0x64` b2 | — | `RibbonController` | as k11 |
| 14 | `0x64` b3 | — | `RibbonController` | as k11 |
| 15–22 | `0x62` b0–b7 | — | `RibbonController` | |
| 23 | `0x65` b3 | — | `DaveSmithController` | `[DaveSmithManager+0xc8]`, the DSF on state; button 15 (ACTIVE) requests the change (*likely*) |
| 24 | `0x65` b2 | — | `InOutMediaController` | nothing: the provider `0x1ced5c` returns 0 for every k except 25 (static, P-F82). On the unit, k24 is the red **WAKE UP** LED, lit only by our own frame (P-F90) |
| 25 | `0x65` b0 | — | `InOutMediaController`, also `ProvisionalUsbChecker` (`0x546fdc`) | the **USB/media indicator**: steady, or blinking on 15/30-tick counters by media state (static); on with a USB stick mounted on a unit (P-F82) |
| 26–29 | `0x61` b4–b7 | `0x69` b4–b7 | `StepController` | page LEDs (*likely*, P-F47 sources) |
| 30–33 | `0x61` b0–b3 | `0x69` b0–b3 | `StepController` | bar LEDs: lit while playing when the bar equals step ÷ 16 (*likely*); k30 came on with PLAY (P-F49) |
| 34 | `0x65` b1 | — | `DaveSmithController` | `[DaveSmithManager+0xac]` |

The same table by byte:

| Byte | b0 | b1 | b2 | b3 | b4 | b5 | b6 | b7 |
|---|---|---|---|---|---|---|---|---|
| `0x61` | k30 +2nd | k31 +2nd | k32 +2nd | k33 +2nd | k26 +2nd | k27 +2nd | k28 +2nd | k29 +2nd |
| `0x62` | k15 | k16 | k17 | k18 | k19 | k20 | k21 | k22 |
| `0x63` | k10 +2nd | k1 +2nd | k2 +2nd | k3 +2nd | k0 +2nd | k6 +2nd | k5 +2nd | k4 |
| `0x64` | k12 | k11 | k13 | k14 | k7 +2nd | k9 +2nd | k8 +2nd | — |
| `0x65` | k25 | k34 | k24 | k23 | — | — | — | — |

"+2nd" means the second bit is at the same bit position in `0x69` (for `0x61`), `0x6A` (for
`0x63`) or `0x6B` (for `0x64`). What a second bit does on the panel (blink, dim or a second
colour) is a *guess*: PANELCOM1 unpacks the second bits into their own arrays, which its port
drivers read, but the port-to-LED wiring was not traced (P-F29).

## What the panel does with the frame

PANELCOM2 copies a CRC-valid frame to its buffer `0x1156` (once its start-up light show is over)
and relays all 128 bytes to PANELCOM1 without using any byte itself. PANELCOM1 acts on byte 0 = 2
(the branch the application always takes):

- `0xc4fd4` and `0xc51c2` unpack the RGB bytes into three 32-byte arrays, `0x1F5E`, `0x1F7E` and
  `0x1F9E`;
- they unpack the bits of `0x61`–`0x65` and `0x69`–`0x6B`, and `0x6E`, into `0x1FBE`–`0x20BF`;
- `0xc54e8` drives P7.5 from `0x66` bit 0 and echoes that bit back;
- the timer-tick port drivers (`0xc550e`, `0xc5664`, `0xc58b0`, `0xc5e0a`) turn the arrays into
  set and clear operations on ports `0x3E0`–`0x3F4`.

The join from the application's byte 0 to PANELCOM1's type-2 branch is **confirmed (static)**.
That those port drivers light the LEDs is *likely* (P-F16, P-F17, P-F29;
[panel-mcus.md](panel-mcus.md)).

## Validation evidence

All of this ran in the emulator with the unchanged 1.60 application, a simulated panel, no audio
engine and no project file. It is not hardware (see [emulation.md](emulation.md)).

**Idle frame (P-F41).** With only neutral input records, once the application has settled:

- the frame is constant except for the pad RGB bytes (k16–31), which blink between (69, 6, 0)
  and 0 on the same frames whether or not there is input. That blink is the pad-calibration gate
  described below;
- bytes `0x61`–`0x6E` read `10 00 7f 71 00 01 00 00 00 5f 70 00 00 04`;
- `0x77` = `0xAA`;
- the interceptor list stays empty.

Triggers (P-F42, P-F45, P-F49). Each change landed in the first frame after the record was
walked. Matched control runs with neutral records showed none of them. A reconciler checked each
frame for unpredicted changes in `0x01`–`0x76`, and the raw diff covers the rest.

| Trigger (input record) | Output change | Basis | Findings |
|---|---|---|---|
| HOLD (button 10, `0x02` b4) | `0x6A` b0 1→0, second press 0→1; latched on release | predicted from the code | P-F40, P-F42 |
| MODE (button 11, `0x02` b5) | `0x64` b0…b3 one-hot 12→11→13→14→12 (`0x71`→`0x72`→`0x74`→`0x78`→`0x71`) | predicted | P-F40, P-F42 |
| TRACK (button 2, `0x01` b4) | `0x6A` b4 1→0, 0→1, 1→0 on presses 1–3; `0x63` b4 stays 1; nothing else | predicted **blind** (predictions hashed before the run) | P-F44–P-F46 |
| STEP 1 (button 21, `0x03` b0), **with dispatch stub** | `0x31`, `0x32`: 0→69, 0→6 (k0 colour, set A) | colour closed statically after it was seen | P-F48, P-F49 |
| PLAY (button 9, `0x02` b3), **with dispatch stub**, first press | `0x6A` b5 0→1 (k6), `0x6B` b4 1→0 (k7), `0x31`–`0x33` → (74, 74, 74) playhead, `0x61` b0 0→1 (k30); `0x69` unchanged | k6, k7 and playhead predicted blind; k30 explained after it was seen | P-F47, P-F49 |
| PLAY, second press | `0x6B` b4 0→1 | declared blind | P-F49 |

Twin checks (P-F43, P-F46):

- Shifted twins hit their neighbours:
  - button 11 instead of 10 leaves `0x6A` b0 alone;
  - button 12 changes `0x31`–`0x33`, `0x61` b4 and `0x6B` b6 instead of `0x64`;
  - FAVORITE (`0x01` b3, next to TRACK) changes nothing;
  - MUTE (`0x01` b5) changes its own predicted bits.
- Bad-CRC twins were rejected with no output change.
- Planted wrong predictions were flagged, both as mismatches and as extra changes.
- Without the stubs, PLAY and STEP 1 change nothing (P-F50).

## Output gates for the silent controls

In the first emulated runs PLAY, STEP 1, pad 0 and button 15 changed no output bits. A static
inventory (P-H16, *likely*) found what gates each one, and P-H17 confirmed the first two:

| Control | Output it should drive | What gates it | Result |
|---|---|---|---|
| PLAY | k6 flag (`0x6A` b5), plus k7, playhead and bar LEDs | `Sequencer::playPauseSequence` (`0x197fd0`) returns early when the sequencer's `AsyncTaskBox` thread-id word reads 0, and otherwise runs only on that thread. The emulator left the word at 0. On a unit the audio thread (*likely*) sets it in processBlock (P-F93) | **confirmed (emulated, stubbed)**, P-F47, P-F49, P-F50; without the stubs, through the audio thread, the same bits: *likely* (P-F94: emulated with an early audio start, not loop-reviewed) |
| STEP 1 | k0 RGB `0x31`–`0x33` | `Sequencer::setStepSequenceData` (`0x19bb74`) runs directly only on the box thread (thread id at `Sequencer+0x1868`). Otherwise it posts a task that never ran in the emulator; on a unit the audio thread runs it at the end of a later `Sequencer::processBlock` (P-F93, S-F011) | **confirmed (emulated, stubbed)**, P-F48–P-F50; without the stubs, through the audio thread, the same bits: *likely* (P-F94: emulated with an early audio start, not loop-reviewed) |
| pad 0 | k16 RGB `0x01`–`0x03` | `TriggerModePadController` colours (`0x1db59c`) first check the pad calibration state. State 2 (the file `/root/data/padcalibration.xml` is missing, as in the emulator) gives the all-pad (69, 6, 0) blink seen at idle, and pad hits are ignored | gate *likely*; not pursued |
| button 15 (ACTIVE) | k23 (`0x65` b3) | the button only writes a request byte (`[DaveSmithManager+0xdc]`). The LED state `[DaveSmithManager+0xc8]` changes only inside `DaveSmithManager::process`, which runs in the audio callback. The emulator has no audio engine (P-F94's run started audio blocks but pressed no button 15) | *likely*; not pursued |

## Unknowns

- The physical LED behind most indices, and what the second bits look like.
- The class of the element behind `0x66` (hard mute is a *guess*), and the meaning of `0x67`.
- Pad and DSF LED output in a run with calibration data and a running audio engine.
