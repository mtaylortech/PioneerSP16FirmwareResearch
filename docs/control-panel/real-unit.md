# The control panel on a real unit (firmware 1.60, 2026-12-15)

Part of [Control panel protocol in firmware 1.60](README.md). Everything else in these pages was worked out from the
code and in an emulator. This page records what **one physical SP-16 on firmware 1.60** did when its panel was used:
which claims it confirms, which it corrects, and what it adds. The biggest addition is the **touch strip**, which is not
in the 128-byte record at all but on a device of its own.

Findings here have the scope **physical-unit** (one unit) and IDs `P-F56`–`P-F73` in the
[findings ledger](../../research-notes/P-control-panel/findings-ledger.md#physical-unit-findings-2026-12-15).
Nothing here upgrades another finding's label: a static or emulated claim that this page does not mention keeps its
label.

## How it was measured

- Access: a root shell over the LINK port from the [netdbg](../upd-agent-guide/NETDBG.md) USB stick (RAM only).
- Tool: [`tools/netdbg/mac/panel_capture.sh`](../../tools/netdbg/mac/panel_capture.sh), which attaches `strace` to the
  application's **UIThread only** (`strace -p <tid> -e trace=read,write,ioctl -xx -tt -s 256`) for up to 60 s, streams
  the trace to the computer and decodes it with [`panel_events.py`](../../tools/netdbg/mac/panel_events.py) and
  [`panel_frames.py`](../../tools/panel/panel_frames.py). One 45 s run traced every non-audio thread (each by its own
  `-p`, never `-f`) to find the strip.
- The owner used the controls on request: idle, PLAY and STOP, pads 1–4, the push encoder, encoders 1–6 one at a time
  (fast, then 5 slow clicks clockwise and 5 counter-clockwise), MASTER fully down and up, and the touch strip in the
  default mode, USER mode and PITCH mode.
- `strace` prints 126 of the 128 bytes of a record with `-s 256` in this mode; one run used `-e read=6` to see all 128.
  Every record in every run (over 100,000) had a valid CRC-16/X-25 and type 1.
- Limits: one unit; directions depend on the owner turning or sliding as asked (one direction was later corrected,
  see DRIVE below). The output side was measured separately, without `strace`: see [Output frames on the unit](#output-frames-on-the-unit).

## What the application does with the panel, per second

| Call (UIThread) | Device | Rate | Finding |
|---|---|---|---|
| `read(fd, buf, 128) = 128` | `/dev/subucom_spi0.1` | **333/s** (every 3.0 ms; gaps 1.5–5 ms) | P-F56 |
| `ioctl(fd, 0x40107000, ptr)` | `/dev/subucom_spi0.1` | **66/s** (every ~15 ms) | P-F56 |
| `read(fd, buf, 1) = 1`, always `0x01` | `/dev/gpiodrv` | 333/s, one per record | P-F65 |
| `read(fd, buf, 4) = 4` | `/dev/cdc_spi2.0` | **only while the touch strip is touched**, ~30–70/s | P-F62 |
| `read(fd, buf, 4)`, four zero bytes; `write(fd, "\xff", 1)` per encoder click | internal sockets | 66/s; per click | (internal wake-ups) |

`/dev/subucom_spi0.0` was not open in the application, and there was no `write()` to the panel (agrees with P-F01, P-F24).
With 25 threads traced, the record rate fell to 275/s; with a full hex dump of each record, to 225/s.

## Confirmed on the unit

| Claim (earlier label) | What the unit did | Finding |
|---|---|---|
| PLAY = `0x02` b3 (k9), STOP = `0x02` b2 (k8) (static) | PLAY and STOP presses set exactly those bits, for 70–120 ms per press | P-F59 |
| Pad *i* at `0x06+2i` (max) and `0x3F+2i` (min) = "PAD *i*+1" (static, emulated) | Pads 1, 2, 3, 4 pressed in order appeared as *i* = 0, 1, 2, 3 | P-F59 |
| Encoders 1–6 at `0x30`…`0x3A`, push encoder at `0x3C`, signed 16-bit counters, app uses `(s16)(new − old)` (static, emulated) | Each encoder moved only its own field, left to right in order; counters pass through 0 to negative normally | P-F60 |
| MASTER at `0x28`, 10-bit, **not** inverted (static) | Swept from 854 down to **0** and up to **1023**; the application's value equals the raw value | P-F61 |
| Input bytes `0x78`–`0x7B` = `66 04` + PANELCOM2 ROM constant (static) | Always `66 04 67 04`; bytes `0x7E`–`0x7F` always `00 00`; `0x5F`–`0x77` all 0 | P-F64 |

## New or corrected

| Topic | On the unit | Finding |
|---|---|---|
| **Touch strip** | Not in the 128-byte record. It is on **`/dev/cdc_spi2.0`** as 4-byte messages: byte 0 = position **0–127 (bottom end 127, top end 0)**, byte 1 = **`0x80` while the finger is down or moving, `0x00` in one message on release**, bytes 2–3 = 0. A held finger repeats its position (±1); a slow slide from bottom to top ramps 127 → 0. Seen in PITCH mode (with and without a pad held); in the default and USER-mode runs the application read nothing from it (with the application frozen, the strip did report in USER mode, but with no release message: P-F92, [own-frames.md](own-frames.md#touch-strip-session-2026-12-16-2022-utc)). This identifies the `Device::Cdc` channel that [other-channels.md](other-channels.md) listed as "meaning unknown" | P-F62 |
| `0x2C`/`0x2E` "touch x/y" | **Not the strip**, and not `0x03FF` at idle: x idles at 1–8 and y at 2–7, and neither changed with any strip use, in any mode. What drives `UITouchPanel` on this model is open | P-F63 |
| Untouched pads | PANELCOM2 sends the real minimum, **not `0xFFFF`**: max and min both 0–2 on most pads, 10–21 on a few. The application's press gate (`60 ≤ min ≤ 0xFFFE`) stays false, so no press is seen | P-F58 |
| Pad pressure and crosstalk | Normal taps peaked at 445–606, a hard tap at 828 (of 1023); a tap lasts 65–100 ms. A hard hit on PAD 1 pushed four other pads over the 60 gate for a single record (3–9 ms) | P-F59 |
| Encoder resolution and sign | **One count per detent** (slow single clicks). Fast turning gives up to ~80 counts/s. **Clockwise = +1** on all six encoders (each was turned clockwise first and counted + first). The push encoder also moves ±1 per click | P-F60 |
| `k14` (`0x05` b4, no label) | **Always set**, at idle and throughout every run. It behaves like a status line from PANELCOM1, not a key | P-F57 |
| Volumes at idle | Raw jitter ±2 counts | P-F61 |
| DRIVE (`0x26`) and HIGH PASS CUTOFF (`0x2A`) | Both sweep the full 10-bit range 0–1023, 1 count per step, no gaps; at rest ±2 mid-travel, 0–1 at the ends. **DRIVE reads 1023 fully left (counter-clockwise) and 0 fully right**: the raw value falls clockwise, and the application's `1023 − v` (P-F35) rises clockwise, from 0 (no drive) at full left. HIGH PASS CUTOFF is wired the same way: 1023 fully left, 0 fully right (swept in a stated direction, P-F73). **LOW PASS CUTOFF and LOW PASS RESONANCE are not in the record**: no byte moved while they were turned | P-F71, P-F73 |
| Panel labels | The test-mode label FAVORITE (`0x01` b3, k1) is the panel's **HOME** button (it fired only when HOME was pressed); BACK (`0x01` b2) is the panel's BACK. MASTER is labelled **MAIN OUT**, DSF DRIVE **DRIVE**, DSF HIGHPASS **HIGH PASS CUTOFF**. The panel has no FAVORITE button | P-F71 |
| `/dev/gpiodrv` | The application also **reads** it: 1 byte, always `0x01`, once per record (other-channels.md listed level writes only) | P-F65 |

## Output frames on the unit

**Method.** `strace` cannot show output frames (the `ioctl` argument is a pointer), so they were read from the
application's memory instead, with [`tools/netdbg/mac/out_capture.sh`](../../tools/netdbg/mac/out_capture.sh):

- A 3 s `strace -p <UIThread> -e trace=ioctl` (one thread, no `-f`) showed `ioctl(6, 0x40107000, ptr)` 66 times per
  second with the **same** `ptr` every time, a stack address in UIThread's stack. The 16-byte descriptor there is
  overwritten between calls, so it cannot be sampled itself.
- Scanning ±16 KB of that stack for a pointer `p` with `[p+0xdc] == [p+0xe4] == 128` and a CRC-valid type-2 frame at
  `[p+0xe0]` found exactly one object: the UIThread object, holding the receive buffer at `+0xd8` and the send buffer
  at `+0xe0`, as [transport.md](transport.md) has it statically. Both pointers stayed put for every check (once a second, over about 12 minutes of sampling).
- [`out_sampler.py`](../../tools/netdbg/mac/out_sampler.py) (Python 2.4 on the unit) reads both buffers through
  `/proc/<pid>/mem` at 100 Hz, with no ptrace and no signals, and streams only changes. UIThread's
  `voluntary_ctxt_switches` rate (one per epoll wake-up: 333 reads + 66 frames) was 400/s with and without sampling,
  so the reading does not slow the application. Out of about 75,000 samples, 0 output copies and 7 input copies were torn (rejected by CRC).
  [`out_events.py`](../../tools/netdbg/mac/out_events.py) decodes the result into a time line of input events and named
  output-field changes. Changes appear in the frame 10–30 ms after the input record that caused them.
- Runs: a 60 s idle run; four guided runs with the owner reading out what the LEDs showed (150 s, 300 s, 191 s, 90 s); and a DRIVE sweep. P-F66.

**Idle frame** (P-F67). It was constant for 60 s, with type 2, `0xAA` at `0x77` and a valid CRC, and nothing in the unused bytes. The layout of
[output-frame.md](output-frame.md) holds. It differs from the emulator's idle frame (P-F41) where the emulator lacked
hardware or data:

- the pads show steady per-track colours, because the calibration file is present, so there is no calibration blink;
- k23 (filter ACTIVE) and k25 are on;
- `0x66` = 0, not 1: the element behind it exists;
- `0x6E` = 1, not 4. Every colour is the palette ÷ 4, which fits a brightness level.

**Colours and RGB LEDs** (P-F68). Bytes c0, c1, c2 are **red, green, blue**; the owner saw PAD 1 red at (17,1,0) and PAD 9 green at (2,18,4). Step keys and pads:

| Index | Confirmed physical | Behaviour |
|---|---|---|
| k0, k15 | STEP 1, STEP 16 | a step key shows a set step in the selected track's colour. While playing, the playhead step is grey (74,74,74) ÷ 4 and moves every 125 ms at 120 BPM |
| k16, k20, k24, k28 | PAD 1, PAD 5, PAD 9, PAD 13 (pad *n* = k(15+*n*)) | a hit, or a trigger during playback, flashes white (18,18,18) and fades back over ~170 ms. Hitting a pad selects its track: that pad turns bright, the previous one dims, and the step keys switch to the new track's steps. Each pad mode (TRACK, MUTE, SLICE, SCALE) recolours the pads; in SCALE all pads are green |

**Single LEDs** (P-F69). On every LED below, only the **second bit** changes; the on bit stays 1. Where the owner could
see the difference (BAR 1/BAR 2), **second bit = dim**, so the second bit marks "dim / not active". That this holds for all of them is *likely*.

| k | Bits | Panel | Behaviour on the unit |
|---|---|---|---|
| k0–k3 | `0x63` b4, b1, b2, b3 / 2nd `0x6A` | TRACK, MUTE, SLICE, SCALE | one pad mode active at a time; the active one has its 2nd bit clear |
| k5 | `0x63` b6 / `0x6A` b6 | REC | 2nd clear while armed |
| k6, k7 | `0x63` b5, `0x64` b4 | transport | PLAY: k6 2nd 0→1 and k7 2nd 1→0; STOP reverses this. Same as the emulated prediction (P-F49) |
| k8, k9 | `0x64` b6, b5 / `0x6B` | SCENE, PATTERN | 2nd clear while the screen is open; the BAR LEDs k26/k27 go off meanwhile |
| k10 | `0x63` b0 / `0x6A` b0 | HOLD | 2nd clear while HOLD is on. It changes **on press**, not on release as written for P-F42 |
| k11–k14 | `0x64` b1, b0, b2, b3 | MODE indicator | one-hot. The default mode is k12, then each press goes k11 → k13 → k14 → k12 (as P-F42) |
| k15–k22 | `0x62` b0–b7 | touch-strip LEDs, **k15 = bottom end, k22 = top end** | follow the finger. In the default mode (k12) they show a 1–4-LED bar, in mode k11 pairs of LEDs, in modes k13/k14 a single dot. With HOLD on, the last position stays lit after lift. P-F70 |
| k23 | `0x65` b3 | ACTIVE (red, filter section) | toggled by each ACTIVE press |
| k26–k29 | `0x61` b4–b7 / `0x69` b4–b7 | BAR 1–BAR 4 (blue) | lit for each bar the pattern has. The selected bar is bright; the others have their 2nd bit set (dim). On a 4-bar pattern each BAR press moved the bright one (P-F73) |
| k30–k33 | `0x61` b0–b3 | bar playback position, bar 1–4 | while playing, the current bar's LED blinks on each beat (~120 ms on every 500 ms at 120 BPM): on a 4-bar pattern k30 → k31 → k32 → k33, 2 s each; off when stopped (P-F73) |
| k34 | `0x65` b1 | OVER (filter section) | lights with loud notes through the filter; the owner identified it as the overdrive indicator |

No LED changed for SHIFT, the encoder push switch, HOME, BACK, or BAR 3/BAR 4 on a 2-bar pattern (on a 4-bar pattern they select their bar). SHIFT+STEP 1 made STEP 1 blink in the
track colour (on ~360 ms, off ~80 ms) until the owner's restore presses (BACK, then STEP 1 on that track); what that shortcut does is not known. (On 2026-12-16, with synthetic input, SHIFT+STEP 1 toggled step 1 steadily, like a plain press, and did nothing in SHIFT+PATTERN mode; the blink was not reproduced, P-F81.) No unmapped byte, no bit that the map gives no LED, and none of
`0x66`–`0x68` or `0x6E` changed in any run. P-F72.

## Still open

- Output LEDs not yet seen change: k4 and k24 (never set by 1.60, P-F82) and k25 (the USB/media indicator, always on
  with the netdbg stick mounted, P-F82), and what `0x66`, `0x67` and `0x6E` do when they change. (Since answered in
  part with our own frames, [own-frames.md](own-frames.md): k24 is the red WAKE UP LED, P-F90; k4 lit nothing visible;
  `0x66` is echoed as input `0x3E` b0, P-F88; `0x6E` had no visible effect, P-F91; `0x67` was never set to 1.)
- What SHIFT+STEP 1 does beyond the step toggle, and what SHIFT+PATTERN mode is for (P-F81).
- Pads other than 1–4, 5, 9 and 13 as inputs; STEP 2–15 as LEDs (their order is *likely* from STEP 1 = k0 and STEP 16 = k15).
- Why the strip reported in PITCH mode but not in the default and USER-mode runs (mode-dependent reporting, or a
  missed touch). (`0x2C`/`0x2E` turned out to be the touchscreen: P-F80, [input-injection.md](../input-injection.md#5-the-touchscreen).)
- The application code that handles `/dev/cdc_spi2.0` beyond the `Device::Cdc` read and decode (P-F05).

## Later: synthetic input (2026-12-16)

The unit was later driven hands-off by a computer, through a RAM-only hook in the application's input path
([input-injection.md](../input-injection.md), findings P-F78–P-F82): every button, encoder and knob, the pads and the
**touchscreen**, which turned out to be fields `0x2C`/`0x2E` (P-F80). The same session explained the three LEDs that never
changed (k4, k24: never set by 1.60; k25: the USB/media indicator, P-F82) and re-tested SHIFT+STEP 1 (P-F81).

