# Transport: device, driver, system calls and CRC

Part of [Control panel protocol in firmware 1.60](README.md). Labels and finding IDs are
explained there.

## Summary

The 1.60 application reaches the control panel through exactly one file descriptor, opened on
`/dev/subucom_spi0.1`. Input records come in with `read()`, 128 bytes each. Output frames go out
with one `ioctl(fd, 0x40107000, &transfer)` per frame. Both directions use 128-byte frames with a
CRC-16/X-25 over bytes `0x00`–`0x7B`, stored little-endian at `0x7C`. **confirmed (static)**
P-F01–P-F05, P-F18, P-F30; **confirmed (emulated)** P-F31–P-F34.

## Where it sits

| Piece | Address | What it does |
|---|---|---|
| `Device::PanelMicon` constructor | `0x384c00` | `open("/dev/subucom_spi0.1", O_RDWR)`, fd stored at `[this+4]` (`0x384c28`/`0x384c30`), then the setup ioctls below |
| `PanelMicon::read` | `0x385174` | tail-calls `read(fd, buf, len)` |
| `PanelMicon::send` | `0x385194` | fills one 16-byte transfer and calls `ioctl` at `0x3851e0`; returns −1 without a call if the fd is negative |
| `PanelMicon::getFd` | `0x384e2c` | only caller is `UIThread::run`, which adds the fd to its `epoll` set |
| `PanelMicon::startTimer` / `stopTimer` | `0x385030` / `0x3850dc` | `TIMER_STATUS` = 1 / 0. `startTimer`'s only caller is `UIThread::run` (`0x56d718`) (*likely*) |
| `UIThread::run` | `0x56d66c` | `epoll` loop on the panel fd, the codec fd, a timer and a socket pair; reads 128 bytes at `0x56d8dc`, converts at `0x56dcc4`, delivers at `0x56dd00`; calls the frame sender at `0x56da10` |
| Frame sender | `0x56d040` | builds and sends one output frame ([output-frame.md](output-frame.md#how-the-frame-is-built)) |
| Record converter | `0x56d1b8` | CRC check, byte-order swap, `1023 − v` on two volumes, type test ([input-record.md](input-record.md#how-the-app-reads-a-record)) |
| CRC routine / table builder | `0x508a08` / `0x508d0c` | table-driven CRC-16; in the mode the panel code uses it is CRC-16/X-25 |

All 23 `ioctl` calls on the panel fd are in `0x384a90`–`0x385208`, and there is no `write()` on
it. The fd leaves the `PanelMicon` object only through `getFd`, and `UIThread::run` only compares
it (P-F02).

## The driver

`subucom_spi` is Pioneer's GPL kernel driver for the panel MCUs (`arch/arm/mach-mx6/subucom_spi.c`
in the 3.0.101 BSP), ioctl magic `'p'`. From the driver source and board file (earlier static
reading, not re-checked by the research loop, *likely*): SPI mode 1 at 1.5 MHz; three minors are
allowed, and `spi0.0`/`spi0.1` are the two panel MCUs. While its polling timer is on, the driver
runs a transfer when the panel toggles its XREADY GPIO, at most every timer interval. Each
transfer is full duplex: it sends the current Tx buffer and receives a 128-byte record.

- `read(fd, buf, 128)` returns the **latest** record. It is a snapshot, not a queue: a record not
  read before the next transfer is overwritten. `poll`/`epoll` report `POLLIN` when a new record
  has arrived. The driver keeps one buffer and one "new record" flag for all readers, so two
  readers steal records from each other.
- The driver keeps the last frame passed to `SUBUCOM_IOC_MESSAGE` in its Tx buffer and sends it
  again on every transfer, so one output frame stays in force until the next one replaces it.
- `SUBUCOM_IOC_MESSAGE(n)` = `_IOW('p', 0, char[16·n])`, so `n = 1` is `0x40107000`. The driver
  accepts it only as a write-direction request with a size that is a multiple of 16, copies the
  transfer descriptors and the data from user space, and never copies anything back: output
  cannot return input (P-F04, P-F30).

## Setup and timer ioctls

All on the panel fd, in the constructor unless noted (P-F02; request numbers from the call sites,
names from the driver header):

| Site | Request | Name | Value |
|---|---|---|---|
| `0x384c50` | `0x80027003` | `RD_BITS_PER_WORD` | read |
| `0x384c80` | `0x40027003` | `WR_BITS_PER_WORD` | 32 (only if not already 32) |
| `0x384ca8` | `0x40017009` | `WR_ENDIAN` | 1 |
| `0x384ccc` / `0x384cfc` | `0x80047004` / `0x40047004` | `RD`/`WR_RX_BYTES` | 128 |
| `0x384d20` / `0x384d50` | `0x80047002` / `0x40047002` | `RD`/`WR_TIMER_INTERVAL` | 3 |
| `startTimer` `0x385058` / `0x385094` | `0x80017001` / `0x40017001` | `RD`/`WR_TIMER_STATUS` | 1 (on) |
| `stopTimer` `0x385104` / `0x38513c`; both destructors | `0x80017001` / `0x40017001` | `RD`/`WR_TIMER_STATUS` | 0 (off) |
| `0x3851e0` (`send`) | `0x40107000` | `SUBUCOM_IOC_MESSAGE(1)` | one transfer |

Three more setters (`0x384e34`, `0x384ef4`, `0x384f98`) exist but have no callers (*guess* that
they belong to `PanelMicon`, by location). The same driver also serves `/dev/cdc_spi2.0`, which
the application sets up with 32-bit words, 4-byte records and interval 3 and reads 4 bytes at a
time; it is not part of the panel path ([other-channels.md](other-channels.md)).

In the emulator, all nine setup and timer ioctls the application issues on start-up returned 0
from the simulated panel, and `UIThread` stayed in its `epoll` loop (P-F31).

## Output: one ioctl per frame

`PanelMicon::send` builds this 16-byte descriptor on the stack and passes its address
(P-F01, P-F03, P-F30):

| Offset | Size | Field | Value |
|---|---|---|---|
| 0 | u8 | `multi_id` | 0 |
| 1 | u8 | (pad) | 0 |
| 2 | u8 | `part_id` | 0 |
| 3 | u8 | `part_num` | 1 |
| 4 | u32 | `bytes` | 128 |
| 8 | u64 | `tx_buf` | address of the 128-byte frame |

The only caller is the frame sender `0x56d040` (call at `0x56d100`); it always passes the
128-byte heap buffer at `[UIThread+0xe0]`, length `[UIThread+0xe4]` = `0x80`.

What makes a frame go out: another thread writes 4 bytes to `UIThread`'s socket pair
(`[UIThread+0x2e8]`); `UIThread::run` wakes and calls the sender. In the emulator the application
sent 1,271 frames in 90 s and 1,054 in 70 s, one `ioctl` per frame, every one 128 bytes, type 2,
`0xAA` at `0x77`, valid CRC (P-F33). That rate follows the host clock under emulation; it is
**not** the hardware rate.

Alternatives ruled out statically (P-F05): `/dev/cdc_spi2.0` gets only setup/timer ioctls and
4-byte reads; `gpiodrv` gets only 1-byte level writes; and the sender is reachable from
`UIThread::run`, so "the application never sends anything and the panel lights its own LEDs" is
refuted (and the emulator then saw the frames, P-F33).

## Input: read() of 128 bytes

`UIThread::run` reads into `[UIThread+0xd8]` and passes a record on only if `read()` returned the
full 128 bytes. The converter `0x56d1b8` then copies it, checks the CRC, swaps the byte order of
the 16-bit fields and returns true only for type 1; the record then goes to `UIInputManager`
under a `trylock` (a record arriving while the previous one is still being handled is dropped).
Details are in [input-record.md](input-record.md).

In the emulator a simulated panel delivered records through `read()` on the panel fd; the
converter saw them byte-exact (P-F32).

## CRC

CRC-16/X-25: reflected polynomial `0x8408` (= `0x1021` reflected), initial value `0xFFFF`, final
XOR `0xFFFF`. Computed over bytes `0x00`–`0x7B` (124 bytes) and stored **little-endian** at
`0x7C`–`0x7D`. Check value: `"123456789"` gives `0x906E`.

| Check | Result | Basis |
|---|---|---|
| Application CRC routine and table | X-25 | static; the converter calls `0x508a08(raw, 124, ctx, 0xFFFF, 1, 1)` |
| Where the input check happens | inside the converter, **before** the type test: `cmp` at `0x56d5e0`, reject at `0x56d5ec`, log `PanelCom : Invalid CRC : expected 0x%04x, received 0x%04x` | P-F30, P-F32 |
| Emulated: bad-CRC twin, a flipped bit at `0x7B`, the CRC stored big-endian | all rejected | P-F32 |
| Emulated: a flipped byte at `0x7E` | accepted, so `0x7C`–`0x7F` are outside the CRC | P-F32 |
| Emulated: application CRC values | equal a reference X-25 | P-F32, P-F33 |
| Input CRC runs on the **raw** buffer | the converter's later copy of `0x78`–`0x79` over `0x7A`–`0x7B` cannot affect it | P-F51 |
| PANELCOM2 | uses the M16C hardware CRC unit (`0xc1070`) over `0x00`–`0x7B`, stored little-endian at `0x7C`; checks incoming frames the same way | framing **confirmed (static)** (P-F18); that the CRC unit's polynomial is X-25 is *likely* (not in code) |

A minimal check in Python (works on Python 2.4 on the unit; `rec` is a 128-byte `str`):

```python
def crc_x25(data):
    crc = 0xFFFF
    for ch in data:
        crc ^= ord(ch)
        for i in range(8):
            if crc & 1: crc = (crc >> 1) ^ 0x8408
            else:       crc >>= 1
    return crc ^ 0xFFFF

ok = crc_x25(rec[:124]) == (ord(rec[124]) | (ord(rec[125]) << 8))
```

[`tools/panel/panel_frames.py`](../../tools/panel/panel_frames.py) has the same for Python 3,
plus builders and parsers for both frame types.

## Using the device from your own code on the unit

No code from this research has opened the panel device or sent a frame on a unit. On one 1.60
unit (2026-12-15/16) the application's own input reads were recorded passively by attaching `strace`
to one of its threads (an attach that once froze every thread, see
[NETDBG.md → Safety](../upd-agent-guide/NETDBG.md#safety)), its LED frames were read from its memory
([real-unit.md](real-unit.md)), and synthetic input was fed through a RAM hook inside the
application rather than through the device ([input-injection.md](../input-injection.md)). What the
static and emulated results imply for someone who opens the device directly:

- The stock application holds the device open and reads every record. A second reader takes
  records from it (one shared "new record" flag), so both will miss input. Reading the panel
  safely means stopping the stock application first; then your code must set 32-bit words,
  128-byte records and the timer itself, as in the table above. How to stop it cleanly, whether
  anything restarts it, and how to get it back without a power cycle have not been worked out or
  tried. Statically it is started once at boot (`rc.local` → `/root/pdj/apl_start`), so plan on a
  power cycle to recover, and do not open `/dev/watchdog`. If the application **crashes** rather than
  being stopped, its own fault handler erases and rewrites the `reserve4` NAND partition (`mtd12`) with
  crash logs, which a power cycle does not undo
  ([NETDBG.md → Safety](../upd-agent-guide/NETDBG.md#safety)).
- Anything you send while the stock application runs is replaced by its next frame (in the
  emulator that came several times a second).
- **Never send a frame whose byte 0 is `0xF0` or higher.** PANELCOM2 treats it as an update
  command and stays in update mode until reset ([panel-mcus.md](panel-mcus.md#update-mode-latch)).
  Send type 2 frames built exactly like the application's.
- [docs/upd-agent-guide/AUTOEXEC.md](../upd-agent-guide/AUTOEXEC.md#reading-the-control-panel)
  describes how to get code onto a unit without flashing it, and repeats these cautions.

## Evidence

P-F01–P-F05 and P-F18 are static (P-H01, P-H07). P-F30–P-F34 come from P-H10: the static part
(P-F30) and the emulated transport run (P-F31–P-F34), in which the reviewer re-ran the whole
check in a separate scratch area and caught every planted bad frame (byte flip, byte 0 = `0xF0`,
big-endian CRC, short CRC range, `0x77` cleared).

## Unknowns

- The real transfer rate and the XREADY cadence of the panel (needs a unit).
- Whether the application ever changes the timer interval after start-up (the setter has no
  callers, so *likely* not).
