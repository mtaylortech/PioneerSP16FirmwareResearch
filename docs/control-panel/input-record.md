# Input record (panel to application, type 1)

Part of [Control panel protocol in firmware 1.60](README.md). Labels and finding IDs are
explained there. Machine-readable version: [data/input-map.tsv](data/input-map.tsv).

## Summary

Each record is 128 bytes, built by the panel MCU PANELCOM2 and read by the application with
`read()`. Byte 0 is 1. Bytes `0x01`–`0x05` hold 37 button bits; `0x06`–`0x25` the highest
reading of each of 16 pads since the last record; `0x26`–`0x2F` three volume controls and a touch
x/y pair; `0x30`–`0x3D` seven encoder counters; `0x3E` bit 0 the hard-mute status;
`0x3F`–`0x5E` the lowest reading of each pad since the last record. All 16-bit values travel
**high byte first**. CRC-16/X-25 over `0x00`–`0x7B` sits little-endian at `0x7C`.

The layout is **confirmed (static)** from both ends: the application's decoder (P-F06, P-F07,
P-F10) and PANELCOM2's report builder (P-F11–P-F13), which agree on all 85 fields the application
uses. It is **confirmed (emulated)** for buttons 2, 6, 9, 13, 15 and 21, pads 0 and 3, volumes 0
and 1, and encoders 1 and 3 (P-F36–P-F39). The names are **confirmed (static)** as the
application's test-mode labels (P-F08, P-F09).

## Byte map

| Offset | Width | Content | Application object (id) | PANELCOM2 source | Findings |
|---|---|---|---|---|---|
| `0x00` | u8 | record type, always 1 | type test only | constant 1 | P-F06, P-F13 |
| `0x01` b0 | bit | **no consumer** | — | low bit of the key shift | P-F10 |
| `0x01` b1 | bit | push switch of the push encoder | `UIRotaryEncoder` id 0 | key matrix | P-F06 |
| `0x01` b2–b7 | bits | buttons k0–5 | `UIButton` 0–5 | key matrix | P-F06, P-F08 |
| `0x02` b0–b7 | bits | buttons k6–13 | `UIButton` 6–13 | key matrix | P-F06, P-F08 |
| `0x03` b0–b7 | bits | buttons k21–28 (STEP 1–8) | `UIButton` 21–28 | key matrix | P-F06, P-F08 |
| `0x04` b0–b7 | bits | buttons k29–36 (STEP 9–16) | `UIButton` 29–36 | key matrix | P-F06, P-F08 |
| `0x05` b0–b3 | bits | buttons k17–20 (BAR 1–4) | `UIButton` 17–20 | key matrix | P-F06, P-F08 |
| `0x05` b4–b6 | bits | buttons k14–16 | `UIButton` 14–16 | **from PANELCOM1** (b6 also from the local key scan) | P-F12, P-F21 |
| `0x05` b7 | bit | **no consumer** | — | — | P-F10 |
| `0x06 + 2i` | u16 BE ×16 | pad i (i = 0–15): highest A/D reading since the last record, then reset to 0 | `UIPad` i, value | A/D max-hold | P-F06, P-F11 |
| `0x26` | u16 BE | volume 0, raw 10-bit; the application uses **1023 − v** | `UIVolume` 0 "DSF DRIVE" | AD7 | P-F09, P-F11, P-F35 |
| `0x28` | u16 BE | volume 1, raw | `UIVolume` 1 "MASTER" | AD3 | P-F09, P-F11 |
| `0x2A` | u16 BE | volume 2, raw; the application uses **1023 − v** | `UIVolume` 2 "DSF HIGHPASS" | AD5 | P-F09, P-F11, P-F35 |
| `0x2C`, `0x2E` | u16 BE ×2 | **touchscreen** x, y (raw A/D; valid x 45–967, y 45–908 on one unit); `0x03FF`/`0x03FF` = the interceptor's "no touch" value. **Not the touch strip**; on a unit they idle at x 1–8, y 2–7, below the valid range | `UITouchPanel` | AD0, AD1 | P-F11; neutral value *likely*; P-F63, P-F80 (physical) |
| `0x30 + 2j` | s16 BE ×6 | encoders 1–6 (j = 0–5), free-running counters | `UIRotaryEncoder` 1–6 | encoder counters | P-F06, P-F11 |
| `0x3C` | s16 BE | push encoder, counter | `UIRotaryEncoder` 0 | encoder counter | P-F06, P-F11 |
| `0x3E` b0 | bit | hard-mute status: the echo of output byte `0x66` bit 0, returned by PANELCOM1 | `UIHardMuteStatus` | from PANELCOM1 | P-F21 |
| `0x3E` b1–b7 | bits | **no consumer** | — | — | P-F10 |
| `0x3F + 2i` | u16 BE ×16 | pad i: lowest A/D reading since the last record, then reset to `0xFFFF` (odd-aligned block) | `UIPad` i, second value | A/D min-hold | P-F06, P-F11 |
| `0x5F`–`0x77` | 25 bytes | not written by PANELCOM2; **no consumer** | — | — | P-F11 |
| `0x78`–`0x79` | 2 bytes | constant `0x66`, `0x04` (from PANELCOM1's ROM); CRC input only | — | PANELCOM1 link | P-F21, P-F52 |
| `0x7A`–`0x7B` | 2 bytes | PANELCOM2 writes a ROM constant here; the application overwrites its copy with `0x78`–`0x79` and reads neither | — | PANELCOM2 ROM | P-F11, P-F51, P-F52 |
| `0x7C`–`0x7D` | u16 LE | CRC-16/X-25 of `0x00`–`0x7B` | converter only | CRC unit | P-F11, P-F32 |
| `0x7E`–`0x7F` | 2 bytes | not written; outside the CRC | — | — | P-F11, P-F32 |

## Buttons

Bit → button id k → test-mode label (P-F06, P-F08). "Observers" are the controllers that
register for that button (static, from `addButtonObserver`; `PowerManager` and
`IScreenSaverManager` also watch all 37, seen in the emulator, P-F37).

| Byte | b0 | b1 | b2 | b3 | b4 | b5 | b6 | b7 |
|---|---|---|---|---|---|---|---|---|
| `0x01` | — | encoder push | k0 BACK | k1 FAVORITE | k2 TRACK | k3 MUTE | k4 SLICE | k5 SCALE |
| `0x02` | k6 SHIFT | k7 REC | k8 STOP | k9 PLAY | k10 HOLD | k11 MODE | k12 SCENE | k13 PATTERN |
| `0x03` | k21 STEP 1 | k22 STEP 2 | k23 STEP 3 | k24 STEP 4 | k25 STEP 5 | k26 STEP 6 | k27 STEP 7 | k28 STEP 8 |
| `0x04` | k29 STEP 9 | k30 STEP 10 | k31 STEP 11 | k32 STEP 12 | k33 STEP 13 | k34 STEP 14 | k35 STEP 15 | k36 STEP 16 |
| `0x05` | k17 BAR 1 | k18 BAR 2 | k19 BAR 3 | k20 BAR 4 | k14 (no label) | k15 ACTIVE | k16 USB STOP | — |

| Buttons | Observer controller |
|---|---|
| k2–k5 TRACK, MUTE, SLICE, SCALE | `PadController` |
| k6–k9 SHIFT, REC, STOP, PLAY | `TransportController` |
| k10–k11 HOLD, MODE | `RibbonController` |
| k12–k13, k17–k36 SCENE, PATTERN, BAR, STEP | `StepController` |
| k15 ACTIVE | `DaveSmithController` (the DSF section) |
| k16 USB STOP | `InOutMediaController` |
| k0, k1, k6 BACK, FAVORITE, SHIFT | also `ViewControllerManager` (emulated, P-F37) |

k14 falls to the default case of the test-mode button handler, so it has no label. Its bit
comes from PANELCOM1 pin P1.7 (P-F21).

The button numbering does not follow the byte order: `0x05` b0–b3 are k17–20 and b4–b6 are
k14–16. That ordering comes from the application's walker (`0x5576e4`–`0x557934`), and the
emulator confirmed it for every bit tried (P-F37, P-F39).

## Pads

Pad i (i = 0–15) is "PAD i+1" on the test page (P-F09). Two values arrive per pad:

- **`0x06 + 2i`**: the highest A/D reading since the previous record. PANELCOM2 resets it to 0
  after sending. The application passes it to `UIPad::update` (`0x55b730`) as the pressure, after
  its pad calibration (`CALIB_VALUE_PAD1`…`16`, from `/root/data/padcalibration.xml`).
- **`0x3F + 2i`**: the lowest reading since the previous record, reset to `0xFFFF`. The block
  starts at an odd offset. The application uses it as a press gate: a bit is set in the pad's
  history when 60 ≤ value ≤ `0xFFFE` (`0x55b8d4`–`0x55b924`). In the emulator, a pad value at
  `0x06` changed the pad only when `0x3F` was also set (P-F38).

An untouched pad, as PANELCOM2 builds it, is max = 0 and min = `0xFFFF`. **On a real unit it is
not:** both values are small (0–2 on most pads, up to 21 on a few), because the min-hold reports
the actual lowest reading. The press gate (`60 ≤ min ≤ 0xFFFE`) is false either way (P-F58,
physical-unit).

The earlier static draft called `0x3F`–`0x5E` unused by the application; that was wrong (P-F06).

## Volumes, touch and encoders

- **Volumes.** Three 10-bit values (0–1023), raw from the MCU A/D. The converter replaces
  `0x26` and `0x2A` with `1023 − v` before anything else sees them, so those two knobs read
  reversed on the wire. The test page labels are DSF DRIVE (id 0, `0x26`), MASTER (id 1, `0x28`)
  and DSF HIGHPASS (id 2, `0x2A`). On a unit MASTER swept the full 0–1023, not inverted
  (P-F61, physical-unit); the other two were not swept. `OutputVolumeController` registers for id 1, and
  `DaveSmithController` for ids 0 and 2 (P-F09). Emulated: `0x26` = 256 reached volume 0 as 767,
  and `0x28` = v reached volume 1 as v (P-F38).
- **Touch.** (Physical-unit correction, P-F62/P-F63: the touch strip is **not** these fields; it
  has its own device, `/dev/cdc_spi2.0`, see [other-channels.md](other-channels.md). On a unit
  these fields idle near 0, not `0x03FF`.) `0x2C`/`0x2E` go to `UITouchPanel::update` (`0x55d7b4`) as a point {x, y} and to
  `TouchDetector` (down, up, move). `0x03FF`/`0x03FF` is the neutral "no touch" value an input
  interceptor writes (*likely*). **They are the LCD touchscreen** (P-F80, physical-unit): the application maps
  raw x/y to screen pixels as `px = round((940 − x) · 0.82949) + 40`, `py = round((y − 87) · 0.51990) + 29` (constants
  read from one unit's live `UITouchPanel` object at `W+0xc2c`; code `0x55d958`–`0x55d9b4`), accepts x 45–967 and
  y 45–908, and needs 4 stable records. Injected values became taps at exactly the predicted pixels. Details and the
  inverse mapping: [input-injection.md → The touchscreen](../input-injection.md#5-the-touchscreen).
- **Encoders.** The MCU sends free-running signed 16-bit counters. The application turns each
  into a per-record difference, `(s16)(new − previous)` (`0x55c348`). It skips the first record
  after start-up. The difference goes to observers unchanged (raw, observer slot 5) and after
  acceleration (slot 4). Ids 1–6 are labelled "6 ENCODER (1)"…"(6)" (positions only), and id 0 is
  "PUSH ENCODER", with its switch at `0x01` b1 (P-F06, P-F09). Emulated: `0x30` +3 gave encoder 1
  a raw delta of +3 (−3 on release), and `0x34` −2 reached encoder 3 (P-F38). On a unit
  (P-F60, physical-unit): one count per detent, **clockwise = +1** on encoders 1–6, each
  encoder moves only its own field, and the push encoder also steps ±1 per click.

## How the app reads a record

1. `UIThread::run` reads 128 bytes. Only a full-length read goes on.
2. **Converter `0x56d1b8`** (P-F30, P-F51): copies the record. It computes the CRC over the
   **raw** buffer and compares it with the little-endian word at `0x7C`; on a mismatch it logs
   `PanelCom : Invalid CRC …` and returns 0. It swaps the 16-bit fields to native order
   (`0x06`–`0x2F`, `0x30`–`0x3D`, `0x3F`–`0x5E`), applies `1023 − v` to `0x26` and `0x2A`, and
   copies `0x78`–`0x79` over `0x7A`–`0x7B`. It returns true only if byte 0 is 1. A CRC-valid
   type 0 passes the CRC check and is then dropped (P-F32).
3. Under a `trylock`, `UIThread` calls the receiver, `UIInputManager` (vtable `0x931288`), slot 2
   `0x55603c`, which jumps to the **walker `0x55767c`** (P-F07).
4. The walker (P-F07, P-F35):
   - copies the record and checks the type again;
   - computes the encoder deltas;
   - runs the **input interceptors** (`0x557d84`–`0x557dc8`, see below);
   - updates the 37 buttons, 3 volumes, touch panel, 16 pads, push encoder, 6 encoders and the
     hard-mute status;
   - saves the record as the "previous" record.

   Every control compares the new value with its stored one and notifies its observers only on
   a change. This is live per-record input, not a calibration or status block (P-F07).

### Input interceptors

Objects derived from `UIInputInterceptor` (vtable `0x931318`) can rewrite the walker's working
copy before the controls see it. There are exactly two subclasses (P-F52):

- `prj::UiInputJammer`. In the emulator it registered about 35 s into the run and was disabled
  at every dispatch (P-F36). That it blocks input while a project is busy is a *guess* from its name.
- `RenderAudioViewController::RenderAudioJob`. That it blocks input while audio is rendered is a
  *guess* from its name.

Each calls only base-class helpers:

| Helper | What it does to the working copy |
|---|---|
| slot 5 `0x55a8e4` | clears all button bits except `0x01` b0–b1, `0x02` b2 and `0x05` b4, b7. `0x02` b2 is forced to an argument: 1 for the jammer, 0 for the render job |
| slot 6 `0x55a948` | zeroes both pad blocks |
| slot 7 `0x55a998` | zeroes `0x30`–`0x3D` and `0x01` b1 |
| slot 8 `0x55a9e4` | sets touch to `0x03FF`/`0x03FF` (jammer only) |

The interceptors never read past `0x5E` and write no settings. Volumes and `0x3E` pass untouched.

### Bytes the application never reads

`0x01` b0, `0x05` b7, `0x3E` b1–b7 and `0x5F`–`0x7B` have no reader in the walker, the
interceptors, the converter or `UIThread` (P-F10, P-F52). `0x78`–`0x7B` are CRC input only. The
saved "previous" record is read back only at `0x30`–`0x3D` (for the encoder deltas). One limit:
for the pad loop and the converter loops, the search for computed accesses rests on loop bounds
derived by hand. The reviewer showed that the automated scanners catch only fixed offsets (P-F55).

## Where each field comes from in PANELCOM2

PANELCOM2's report builder `0xc2408` fills the record in its Tx buffer at `0x1056` (P-F11):

- **Keys:** a 4-column × 9-row matrix. Columns P3.3–P3.6 are driven by `0xc1816`; the rows are
  read by `0xc191c` and debounced into `0x13B8`–`0x13DB`. They are shifted into `0x01`–`0x05`,
  seven keys per byte plus a low bit.
- **Pads:** the A/D scan `0xc097e`. Per pad it keeps a running maximum (`0xEDE + 2i`) and minimum
  (`0xEFE + 2i`). The builder copies both and resets them to 0 and `0xFFFF`.
- **Volumes:** AD7, AD3 and AD5. **Touch:** AD0 and AD1.
- **Encoders:** quadrature scans `0xc12f0` and `0xc14a0` count into `0xF28 + 2j`.
- **From PANELCOM1:** link bytes become `0x05` b4–b6 and `0x3E` b0
  ([panel-mcus.md](panel-mcus.md#panelcom1-to-the-application)).
- **Write order:** every 16-bit field is written high byte first, then the CRC (hardware unit,
  `0xc1070`) little-endian at `0x7C`.

The reviewer's join of the two ends (85 fields, 0 mismatches) caught a deliberately shifted pad
block, a moved volume word, a reversed byte order and six planted listing errors (P-F11).

In normal running PANELCOM2 sends only type 1. Types `0xF0` and above appear only after the host
has sent an update command (P-F13).

## Validation evidence

| Check | Result | Findings |
|---|---|---|
| Neutral records (no buttons, pads 0, constant encoders and volumes, touch `0x03FF`) | no button, pad or encoder event after the first record. Only the volumes' smoothing filters settle over records 1–4 | P-F36 |
| `0x02` b3 | button 9 (PLAY) pressed, then released; observers `TransportController`, `IScreenSaverManager`, `PowerManager` | P-F37 |
| `0x03` b0 / `0x02` b0 / `0x02` b7 / `0x05` b5 | buttons 21 / 6 / 13 / 15 | P-F37 |
| `0x06` = 512 (with `0x3F` set) / `0x0C` = `0x0180` | pad 0 = 512 / pad 3 = 384 | P-F38 |
| `0x26` = 256 / `0x28` = v | volume 0 = 767 / volume 1 = v | P-F38 |
| `0x30` +3 / `0x34` −2 | encoder 1 raw delta +3 (−3 on release) / encoder 3 | P-F38 |
| Twins shifted by one field | hit the neighbouring control: PLAY shifted → buttons 8 or 10; pad value at `0x08` → pad 1; volume at `0x2A` → volume 2 = 255; encoder field shifted → encoder 2 | P-F39 |
| Twins with a bad CRC | rejected in the converter; no walk, no event | P-F39 |
| Planted wrong predictions (the PLAY bit claimed as k7, and four more by the reviewer) | flagged by the reconciler | P-F39 |

Input observers registered only 84–87 s into an emulated run (load-dependent), so stimuli had to
come after that (P-F37).

## Unknowns

- The physical control behind each label (most were matched on a unit: [real-unit.md](real-unit.md)). The touch
  input is the touchscreen (P-F80), not the touch strip.
- At run time, which of PANELCOM1's link and PANELCOM2's own key scan sets `0x05` b6 (P-F12).
- How the stock pad calibration maps raw readings to velocity (not traced).
