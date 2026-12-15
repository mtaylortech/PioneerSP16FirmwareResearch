# The control panel on a real unit (firmware 1.60, 2026-12-15)

Part of [Control panel protocol in firmware 1.60](README.md). Everything else in these pages was worked out from the
code and in an emulator. This page records what **one physical SP-16 on firmware 1.60** did when its panel was used:
which claims it confirms, which it corrects, and what it adds. The biggest addition is the **touch strip**, which is not
in the 128-byte record at all but on a device of its own.

Findings here have the scope **physical-unit** (one unit, one session) and IDs `P-F56`–`P-F65` in the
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
- Limits: one unit; directions depend on the owner turning or sliding as asked; LED/display output frames were not
  captured (the output `ioctl` passes a pointer, so `strace` does not show the frame).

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
| **Touch strip** | Not in the 128-byte record. It is on **`/dev/cdc_spi2.0`** as 4-byte messages: byte 0 = position **0–127 (bottom end 127, top end 0)**, byte 1 = **`0x80` while the finger is down or moving, `0x00` in one message on release**, bytes 2–3 = 0. A held finger repeats its position (±1); a slow slide from bottom to top ramps 127 → 0. Seen in PITCH mode (with and without a pad held); in the default and USER-mode runs the application read nothing from it. This identifies the `Device::Cdc` channel that [other-channels.md](other-channels.md) listed as "meaning unknown" | P-F62 |
| `0x2C`/`0x2E` "touch x/y" | **Not the strip**, and not `0x03FF` at idle: x idles at 1–8 and y at 2–7, and neither changed with any strip use, in any mode. What drives `UITouchPanel` on this model is open | P-F63 |
| Untouched pads | PANELCOM2 sends the real minimum, **not `0xFFFF`**: max and min both 0–2 on most pads, 10–21 on a few. The application's press gate (`60 ≤ min ≤ 0xFFFE`) stays false, so no press is seen | P-F58 |
| Pad pressure and crosstalk | Normal taps peaked at 445–606, a hard tap at 828 (of 1023); a tap lasts 65–100 ms. A hard hit on PAD 1 pushed four other pads over the 60 gate for a single record (3–9 ms) | P-F59 |
| Encoder resolution and sign | **One count per detent** (slow single clicks). Fast turning gives up to ~80 counts/s. **Clockwise = +1** on all six encoders (each was turned clockwise first and counted + first). The push encoder also moves ±1 per click | P-F60 |
| `k14` (`0x05` b4, no label) | **Always set**, at idle and throughout every run. It behaves like a status line from PANELCOM1, not a key | P-F57 |
| Volumes at idle | Raw jitter ±2 counts. DSF DRIVE (`0x26`) and DSF HIGHPASS (`0x2A`) were not swept, so their inversion is still static only | P-F61 |
| `/dev/gpiodrv` | The application also **reads** it: 1 byte, always `0x01`, once per record (other-channels.md listed level writes only) | P-F65 |

## Still open

- The output side on hardware: which LED each output-frame index lights (needs the frame behind the `ioctl` pointer,
  for example by reading UIThread's stack from `/proc/<pid>/mem` at the call).
- DSF DRIVE and DSF HIGHPASS sweeps, the remaining 12 pads, STEP/BAR and the other keys.
- Why the strip reported in PITCH mode but not in the default and USER-mode runs (mode-dependent reporting, or a
  missed touch); and what, if anything, sets `0x2C`/`0x2E`.
- The application code that handles `/dev/cdc_spi2.0` beyond the `Device::Cdc` read and decode (P-F05).
