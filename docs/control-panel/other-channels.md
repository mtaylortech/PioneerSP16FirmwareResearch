# Other channels: what does not carry panel data

Part of [Control panel protocol in firmware 1.60](README.md). Labels and finding IDs are
explained there.

The 1.60 application opens several other device nodes near the panel code. This page records
what each one does, so nobody has to re-check them. **None carries panel records or frames.** All
**confirmed (static)** unless noted. One of them, `/dev/cdc_spi2.0`, turned out on a real unit to
carry the **touch strip**, which is not part of the panel record ([real-unit.md](real-unit.md)).

| Channel | What the application does with it | Findings |
|---|---|---|
| `/dev/subucom_spi0.0` | Never opened. It is PANELCOM1's host link, used only by the updater. The application names exactly one `subucom` node, `spi0.1` | P-F24 |
| `/dev/cdc_spi2.0` | `Device::Cdc` (constructor `0x384364`): setup ioctls (32-bit words, 4-byte records, interval 3), timer on/off together with the panel, and 4-byte `read()`s (`0x3848c8`) decoded as `(127 − b0) \| b1 << 8`. No `SUBUCOM_IOC_MESSAGE` and no `write()`. **It is the touch strip** (physical-unit, see [below](#devcdc_spi20-the-touch-strip-physical-unit)) | P-F05, P-F62 |
| `gpiodrv` | 1-byte `lseek` + `write` level writes (fd attribution *inferred* from the object design). On a unit, UIThread also **reads** 1 byte from `/dev/gpiodrv` once per input record (333/s), always `0x01` (physical-unit) | P-F05, P-F65 |
| `/dev/ttymxc1` | Used only by a test-mode serial loopback test (details below) | P-F53 |
| `/dev/din_midi` | MIDI realtime output only (details below) | P-F54 |
| Input record bytes `0x78`–`0x7B` | CRC input only; no other reader in the application | P-F51, P-F52 |

## `/dev/cdc_spi2.0`: the touch strip (physical-unit)

Found on one 1.60 unit on 2026-12-15 (P-F62; [real-unit.md](real-unit.md)). The vertical touch
strip to the left of the pads sends 4-byte messages on SPI bus 2, chip select 0, which UIThread
reads in the same loop as the panel:

| Byte | Meaning |
|---|---|
| 0 | Position, 0–127. **Bottom end = 127, top end = 0** |
| 1 | `0x80` while the finger is down or moving; `0x00` in the single message sent on release |
| 2–3 | `0x00` |

- Messages arrive only while the strip is touched (about 30–70 per second while moving, repeats
  while held), plus one on release. With the decode above, the application's value is 0 at the
  bottom and 127 at the top, with bit 15 set while touching.
- They were seen in PITCH mode, where moving the strip bent the pitch of a held pad. In the runs in
  the default and USER modes the application read nothing from this device.
- `panel_frames.parse_strip()` decodes a message.

## `/dev/ttymxc1`: a test-mode loopback

The string (`0x930d14`) is referenced by exactly four literal-pool words. All four sit in a
test page, `DeviceTestPage` (vtable `0x92eca8`):

- **Opening the port.** Its button handler opens the port at `0x5421fc`: `O_RDWR`, raw mode
  through `TCGETS`/`TCSETS`, and `cflag |= 0x200`.
- **The test.** `0x54214c` writes the four bytes `00 55 AA FF`. `DeviceTestPageReceiveThread::run`
  (`0x542440`) polls for 2 s, reads four bytes, compares them, and shows **OK** or **NG**.
- **Test mode only.** `DeviceTestPage` is built only under the test-mode component constructor
  `0x552038`. That is reached only when bit 0 of a flags byte is set (`0x56f804`), and that bit
  comes from the command-line word `testmode`.

A copy of the setup at `0x5420dc` has no caller. So the port is the panel-test UART checked with a
loopback plug (*likely*), unrelated to the panel link (P-F53, consistent with P-F24).

## `/dev/din_midi`: MIDI realtime out

`MidiManager`/`MidiSender` code opens the device lazily, `O_RDWR`, into `[obj+0x88]`
(`0x14a1b8`, `0x14b648`). Its only I/O is `ioctl(fd, 0x40047000, &int)` at `0x14886c`:

- `int` = 0–5 for the MIDI realtime messages. The mapping to `0xF8`/`FA`/`FB`/`FC`/`FE`/`FF` comes
  from the JUCE predicate names and was not verified by the reviewer;
- `int` = `b0 << 24 | b1 << 16 | b2 << 8 | 0xFF` for a 3-byte song position;
- any other message is only logged (`MIDI message = 0x%x`).

It carries no panel data (P-F54, **confirmed (static)** at medium confidence: that there is no
`read`/`write` on the fd rests on a heuristic search). Which settings turn MIDI clock output on
was not traced.

## Input bytes `0x78`–`0x7B`

PANELCOM2 fills `0x78`–`0x79` with PANELCOM1's ROM word (`0x66`, `0x04`) and `0x7A`–`0x7B` with
its own ROM constant. Both pairs are *guessed* to be firmware ids. In the application
(P-F51, P-F52):

- the CRC is computed over the raw buffer, so these bytes count only as CRC input;
- the converter then copies `0x78`–`0x79` over `0x7A`–`0x7B` in its output, and nothing reads
  either pair afterwards:
  - the walker's fixed loads stop at `0x3E`;
  - its pad loop reads only `0x06`–`0x25` and `0x3F`–`0x5E`;
  - the two input interceptors stop at `0x5E`;
  - the saved record is read back only at `0x30`–`0x3D`;
  - the converter output leaves `UIThread` only to the converter and the receiver.

The limits are in [input-record.md](input-record.md#bytes-the-application-never-reads). A
kernel-side consumer was out of scope (P-F55).
