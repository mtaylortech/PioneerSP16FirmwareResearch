# The panel microcontrollers: PANELCOM2 and PANELCOM1

Part of [Control panel protocol in firmware 1.60](README.md). Labels and finding IDs are
explained there.

## Summary

The panel has two Renesas M16C/60-family microcontrollers. Their firmware ships as
`PANELCOM1.mot` and `PANELCOM2.mot` in the 1.60 update. Both are programmed through the panel
link.

- **PANELCOM2** sits on `/dev/subucom_spi0.1`, the only panel device the application opens. It
  scans most of the panel and builds every input record. It relays every application frame to
  PANELCOM1 without using any byte of it.
- **PANELCOM1** sits on `/dev/subucom_spi0.0`, which the application never opens. It scans three
  buttons, sends them back through PANELCOM2, and unpacks the LED frame into its port drivers.

Everything on this page is **confirmed (static)** at the level of the code: the reviewer
re-traced each claim and the searches caught planted errors. The MCUs were **never run or
emulated**, and the physical wiring between them is matched in code only (*likely*) (P-F11–P-F24,
P-F29).

Method: each `.mot` S-record file was converted to a flat 1 MiB image and analysed with Ghidra
12.1.4 headless, language `M16C/60:LE:16:default`, and with ranged disassembly where Ghidra's
listing had gaps. Vector and SFR names come from the M16C/62P/65 map, and the vector names are a
*guess*. Addresses below are flat-image addresses.

## The messages between the three parts

```
EP085_Main_R ── /dev/subucom_spi0.1 ──► PANELCOM2 ── link (unit 0x258) ──► PANELCOM1
  sends type 2 (LEDs)                   CRC check, copy to 0x1156,          type 2 → LED arrays
                                        relay all 128 bytes                 → port drivers; 0x66 → P7.5
  reads type 1 (input) ◄─────────────── builds the report from its own  ◄── link frame: 3 keys,
                                        scans + PANELCOM1's link bytes      echo of 0x66, ROM word
```

## PANELCOM2

**Start-up.** The reset entry is `0x11a80`. It sets `INTB` to `0x10000` and runs the boot code.
The boot code goes into the update loop if the boot predicate `0x102de` says the application area
is empty. Otherwise it sets `INTB` to `0xC0000` and enters the application through `INT #0x3F`:
the normal entry `0xc217a`, whose main loop `0xc21b8` runs the state machine `0xc31dc` on `0xE72`
(*likely*).

**Host link (to the i.MX6).**

- Serial unit 0 is clock-synchronous, with DMA.
- `0xc2a56` arms one exchange. The CPU sends byte 0 of the report from `0x1056`, DMA0 sends the
  other 127 bytes from `0x1057`, and DMA1 receives the host frame into `0xF54`.
- The buffer index `0x137D` is always 0, so only one buffer pair is used (P-F11).

**Report (input record).** The builder `0xc2408` fills `0x1056` from the scans. Every field
and its source is in [input-record.md](input-record.md#where-each-field-comes-from-in-panelcom2).
Scans run in the Timer A0 interrupt (vector 21, `0xc3982`) through the phase scheduler `0xc381c`
(*likely*):

| Scan | What it does |
|---|---|
| `0xc1816` | drives the key columns |
| `0xc191c` | reads the key matrix and debounces it |
| `0xc097e` | the A/D scan: pad max/min, volumes, touch |
| `0xc12f0`, `0xc14a0` | the encoder scans |

**Incoming host frames: the receive interrupt `0xc2e56` (vector 12, DMA1 complete)**
(P-F14–P-F17):

- **Byte 0 below `0xF0`: data.** There is no test for 1 or 2 here; `0x00`–`0xEF` are all treated
  the same. PANELCOM2 refills and re-arms its report. It copies the 128 bytes to `0x1156` only if
  two things are true: the CRC of `0x00`–`0x7B` equals the little-endian word at `0x7C`, and the
  start-up light show is over (counter `0xE78` has reached 400). A bad frame is dropped and the
  previous LED state stays.
- **Byte 0 of `0xF0` or more: command.** See the update-mode latch below.
- PANELCOM2 itself reads only byte 0 of `0x1156`. Its link sends byte 0 by CPU and DMA2 sends the
  other 127 bytes from `0x1157`, so **all 128 bytes go to PANELCOM1**. No port write in PANELCOM2
  depends on the frame (P-F16). The link runs on its own pace: it is re-armed at the end of each
  link interrupt, not triggered by the host copy.

**Start-up light show.** While `0xE78` < 400, the link interrupt calls `0xc2b16`, which writes
colour ramps into the PANELCOM1-bound buffer in steps of 3. That matches the RGB layout. Host data
is dropped during this time (P-F17). That this is a power-on LED animation is a *guess*.

**What PANELCOM2 sends.** In normal running it sends only type 1. Byte 0 = 0 exists only in the
initial `memset`, and a fill always overwrites it before the first send. The start-up/watchdog
path `0xc298e` re-sends without recomputing the CRC, so that frame carries a stale CRC field
(P-F13).

### Update-mode latch

**A host frame whose byte 0 is `0xF0` or higher sets the latch `0x137F`** (only writer
`0xc2e74`). The latch is outside the RAM cleared at start-up and is never cleared afterwards, so
PANELCOM2 stays in this mode **until reset**. The frame also forces the light-show counter to 400.
After that, every frame takes the latched path `0xc2fce` (P-F14, P-F15):

| Frame | Effect (latched) |
|---|---|
| any `0xF0`–`0xFF` with byte 1 = 0 | copied and relayed like data, with a report reply |
| `F0 01` | `0x1157` := 1, update request `0x1380` (main state 2 → update entry `0xc3f9c`), reply prepared, **no DMA re-arm** |
| `F7 01` | hands the update server start to PANELCOM1 (the link sends `F7 01` on), sets port bits |
| `0xF0`–`0xFD` with another byte 1 | classifier `0xc4238` only: copied to the update buffer when the update state is 2 |
| `0xFE`/`0xFF` with byte 1 ≠ 0 | no consumer, and the host DMA is **not re-armed**: the link stalls until the state-2 watchdog (*likely*) |

The application never sends such a frame (P-F26). These are the codes the stock updater uses to
reprogram the panel MCUs. **Anyone writing to the panel device must keep byte 0 below `0xF0`.**

## PANELCOM1

**Start-up.** The reset entry is `0x120ac`. As in PANELCOM2, it goes through the boot code, then
`LDINTB #0xC0000` and `INT #0x3F` into the application main `0xc3816`. The main loop `0xc3866`
runs the state machine `0xc44a2` and the link send `0xc41d2` (*likely*).

**Interrupts** (*likely*; vector names *guess*):

| Vector | Handler | What it does |
|---|---|---|
| 12 | `0xc4338` | completes an exchange on unit 0, its own host link (Rx `0x1E52`, Tx `0x1DD0`) |
| 42 | `0xc437a` | completes the PANELCOM2 link receive (Rx `0x1C4E`) |
| 21 | `0xc6582` | Timer A0 tick: key debounce `0xc1a34`, or the LED/port drivers through `0xc6364` |
| 14 | `0xc1324` | A/D |
| 6 | `0xc65ee` | unit-0 watchdog |

**Unit 0.** Its Tx buffer `0x1DD0` is written only by the update server. The stock application
never opens `spi0.0`, so in normal running this link is idle. It is used during panel updates
(P-F23, P-F24).

### PANELCOM1 to the application

This is how PANELCOM1's input reaches the application. Each hop is traced statically (P-F19,
P-F21):

| PANELCOM1 source | Link frame | PANELCOM2 | Input record | Application |
|---|---|---|---|---|
| pin P1.7 (active-low, debounced into `0x1487`) | byte 1 b0 | `0x13B7` | `0x05` b4 | k14 (no label) |
| pin P1.5 (`0x1489`) | byte 1 b1 | `0x13B6` | `0x05` b5 | k15 ACTIVE |
| pin P1.6 (`0x1488`) | byte 1 b2 | `0x13B8` (also written by PANELCOM2's key scan) | `0x05` b6 | k16 USB STOP |
| `0x20BE` = echo of application output byte `0x66` b0 | byte 2 | `0x14F1` | `0x3E` b0 | `UIHardMuteStatus` |
| ROM bytes `04 66` | bytes `0x7E`–`0x7F` | `0xE62` (the link receive buffer `0x11D8` + `0x7E`) | `0x78` = `0x66`, `0x79` = `0x04` | CRC input only (P-F52) |

How the link frame is built:

- The main loop sends on a 1→0 edge of P7.3, which PANELCOM2 drives.
- The header builder `0xc403a` writes byte 0 = 1, byte 1 from the three keys, byte 2 from
  `0x20BE`, and the ROM word at the end.
- DMA2 sends the frame from `0x1D50`.
- Nothing else can write those bytes between the build and the send in normal mode (P-F19).

So "the application never sees PANELCOM1 input" is refuted. The application reads only
`spi0.1`, and PANELCOM1 is clock-synchronous with an external clock, so an asynchronous UART such
as `/dev/ttymxc1` cannot drive it (*likely*). The app's actual use of `/dev/ttymxc1` is shown in
[other-channels.md](other-channels.md) (P-F24, P-F53).

The frame rotation `0xc3e5c` (link frame types 1/2/3 with a checksum at `0x32`) runs only after
the `F7 01` update-server start. The earlier static draft had it as normal traffic. It does not
affect the input record apart from the `F7 01` frame's bytes 1 and 2 (P-F23).

### The application's frame in PANELCOM1

The link receive interrupt `0xc437a` acts as follows (P-F29; the unpack routines *likely*):

| Received frame | What PANELCOM1 does |
|---|---|
| byte 0 = `0x99` | sets a flag |
| `F0 00` | echoed |
| `F7 01` | starts its update server |
| byte 0 below `0xF0` | runs the unpack `0xc51c2`, the P7.5 driver `0xc54e8`, and copies bytes `0x67` and `0x68` |

The unpack `0xc51c2` handles only byte 0 = 2 or 3. The application always sends 2, so only the
type-2 branch runs; nothing in the application feeds the type-3 branch (P-F29). The type-2 branch
unpacks the RGB and bit fields into the arrays that the port drivers read
([output-frame.md](output-frame.md#what-the-panel-does-with-the-frame)).

## The link between the MCUs

Both MCUs use serial unit `0x258` (Tx `0x25A`, Rx `0x25E`) with byte-identical setup code
(PANELCOM1 `0xc40a8`/`0xc4080`, PANELCOM2 `0xc28f4`/`0xc28d4`). Frames are 128 bytes: the CPU
sends byte 0 and DMA the other 127. PANELCOM1 is the clock master (mode register 1); PANELCOM2
uses an external clock (mode register 9) and drives the P7.3 strobe. `F0 00` and `F7 01` are
handled the same way on both sides. All of this matches in code (P-F20). That the pins are wired
to each other on the panel board is *likely* only.

## CRCs

The host link uses the M16C's hardware CRC unit (`0xc1070`: data register `0x3BC` preset to
`0xFFFF`, bytes into `0x3BE`, result inverted). That is X-25 if the unit computes the reflected
CCITT polynomial, which is a property of the hardware and not visible in the code (*likely*).
PANELCOM2's update-mode replies use a software CRC (`0xc0fe0`) that, as written, is not X-25
(*guess*, unchecked).

## Unknowns

- MCU behaviour at run time (P-H12, deferred: emulating M16C firmware is a large job).
- The port-pin-to-LED map, and therefore which physical LED each output index lights.
- PANELCOM1's encoder counters `0x1470`/`0x1474`: no writer found. The rotation key bytes
  `0x148A`–`0x14C5` are written only by zero-init.
- Who sits on PANELCOM1's unit 0 during an update (*guess*: the updater on the i.MX6 through
  `spi0.0`).
