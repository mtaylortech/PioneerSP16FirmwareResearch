# Pro DJ Link on the SP-16 (firmware 1.60)

**In short:** with **SYNC SOURCE SELECT = PRO DJ LINK**, the SP-16 **follows the tempo of a Pro DJ Link tempo master**,
taken from the master's CDJ status packets. It keeps the last tempo when the master goes away. It does **not** start
or stop its sequencer from the link, ignores mixer packets and master hand-off requests, and never takes a player
number itself.

This was worked out on 2026-12-15 by reading the 1.60 application (static) and then testing on one physical 1.60 unit:
a computer on the LINK port acted as a CDJ with [`tools/netdbg/prodjlink/fakecdj.py`](../tools/netdbg/prodjlink/fakecdj.py),
and the application's sync state was read from its memory, read-only, with
[`link_state.py`](../tools/netdbg/prodjlink/link_state.py) over a [netdbg](upd-agent-guide/NETDBG.md) root shell.
The owner watched the screen. The protocol itself is documented by Deep Symmetry's
[DJ Link Ecosystem Analysis](https://djl-analysis.deepsymmetry.org/) ("dysentery"); this page only describes what the
SP-16 does with it. Packet offsets below count from the start of the UDP payload, as in that analysis.

Labels: **confirmed (static)** = read from the code; **physical** = seen on one unit; **likely**, **guess** as in the
rest of this repository. Addresses are 1.60 virtual addresses of `EP085_Main_R` (SHA-256 `3d1392a6…5464`).

## What the unit did

| Test (fake CDJ as player 2) | Result | Scope |
|---|---|---|
| Keepalives plus beat packets only, 120 BPM, 30 s | No effect. Expected: beats count only from the current master, and only a status packet makes a player master | Physical; reason confirmed (static) |
| Keepalives plus CDJ status (playing, master, 120.00 BPM) and beats | Accepted: the unit took player 2 as master and stored 120.0 as the link tempo (memory read). Nothing visible changed, because the project was already at 120. The BPM on the home screen was grayed out with **LINK** lit | Physical |
| The same at **97.00 BPM** | The stored link tempo went **120.0 → 97.0 within 5 s**; the BPM QUANTIZE screen showed **97.0**, and **AUTO** under MASTER PLAYER SELECT lit during the run | Physical (memory and screen) |
| After the sender stopped | Tempo stayed at 97.0 and the master stayed player 2 | Physical |
| Transport | The sequencer did not start or stop from the link in any run | Physical; no start/stop path in the handlers (static) |

To get the unit's own tempo back: set SYNC SOURCE SELECT to INTERNAL, or power-cycle.

## The SP-16's own packets

Seen on the LINK port (sender's MAC and IP left out here):

| Packet | Port | Contents |
|---|---|---|
| Keepalive, type `0x06`, 54 bytes, every ~2.07 s | 50000 | Name `TORAIZ`; bytes `0x20`–`0x21` = `01 03` (a CDJ sends `01 02`); device number **`0x41` (65)**, outside 1–4; byte `0x34` = **`0x09`** (Deep Symmetry lists `01` for a player and `02` for a mixer; `09` is not documented there, *likely* a device-kind code) |
| Type `0x10`, 36 bytes | 50002 | Sent within ~3 ms of the first keepalive from a new device. Name `TORAIZ`, device `0x41`, **empty body**; its length field holds the **total** length (`0x24`), where status/beat packets count only the bytes after `0x24`. *Likely* a hello; nothing in the receive path depends on an answer |

Because the device number is 65, the SP-16 never occupies a player slot, never sends CDJ status or beats, and cannot be
tempo master.

## How the application handles incoming packets (confirmed, static)

```
UdpServer -> OperatingManager UdpServerCallback 0x5131f8
   port 50002 -> 0x512a50        port 50001 -> 0x5130e8
   header check 0x512284: the "Qspt1WmJOL" magic, then (type at 0x0a, byte 0x1f) looked up in a table at 0x92b838:
     type  05 06 0a 10 11 12 13 16 19 1a 1b 1d 26 27 28 29 2a
     0x1f  01 01 01 01 01 01 01 01 01 01 01 01 01 01 01 01 00
   -> ProDjLink callback thunks -> NetworkManager (ProDjLinkCallback vtable 0x92cde0)
port 50000: its own parser (0x50f83c / 0x50ec10); a keepalive is accepted when byte 0x0b = 00 and byte 0x20 = 01
```

| Type | Handler | What it does |
|---|---|---|
| `0x0a` CDJ status (50002) | `0x51f0d8` | Real handler, below |
| `0x28` beat (50001) | `0x51e6b0` | Real handler, below |
| `0x29` mixer status, `0x26` master hand-off request, `0x27` | empty (`bx lr`) | Ignored: no DJM is needed, and hand-off is not answered |
| `0x10` on 50002 | no-op | Ignored on receive |

No check looks at the model name, the IP address or the packet's length field.

Both real handlers return at once unless:

- the device number is 1–4 (status: byte `0x24`; beat: byte `0x5f`), and
- the sync source (setting 45, `NetworkManager` state `+0x654`) is **241**. The menu order INTERNAL, PRO DJ LINK,
  DIN MIDI, USB MIDI maps to 240–243; 241 = PRO DJ LINK was confirmed by reading the value on the unit.

**Status (`0x0a`):**

1. **Choosing the master.** With MASTER PLAYER SELECT = AUTO (setting 23 = 0, state `+0x5a0` clear), the first status
   packet with the master flag (`0x20` in the F byte, `0x89`) makes that player the master (`+0x59c`). Setting 23 = 1–4
   fixes the master to that player instead.
2. Packets from any other player are dropped; the master's 212 bytes are kept per player.
3. **Tempo** = the 32-bit word at `0x90` with bit 31 cleared (BPM × 100), times the pitch at `0x8c` (or `0x98` when bit
   `0x04` of byte `0x9d` is set). It is compared with the stored tempo, clamped, and stored.
4. Byte `0x9d` bit `0x01` sets the sync mode field `+0x650` (setting 44, values 193–195, *likely* BPM / BEAT / BAR SYNC
   from the string order). A "first contact" path (`+0x658` = 0) did not block the tempo on the unit.

**Beat (`0x28`):** accepted only from the current master. It stores the beat per player and uses the BPM at `0x5a`,
the pitch at `0x54` and the beat-in-bar at `0x5c` (with a clock object at `+0x670`).

## Tools

All three are in [`tools/netdbg/prodjlink/`](../tools/netdbg/prodjlink/) and need a computer on the SP-16's LINK port.

- `listen.py`: logs Pro DJ Link traffic (ports 50000–50002). Passive.
- `fakecdj.py`: acts as player 1–4. Keepalives always; `--bpm` sends beats; **`--status` sends CDJ status, which makes
  the SP-16 take this tempo** (it then keeps it). At most 60 s per run. Uses a locally administered MAC address by
  default.
- `link_state.py`: finds the application's `NetworkManager` (`find`, a heap scan for vtable `0x92cd78`) and decodes the
  sync state (`read`): sync source, sync mode, master player, fixed master, players seen, link tempo. It reads
  `/proc/<pid>/mem` with `dd` over SSH: no ptrace, no writes, the application keeps running. The addresses are for
  1.60 only.

## Open

- What the SP-16's `0x10` packet and the keepalive's `0x34` = `0x09` mean to other devices (a real CDJ or DJM, or
  rekordbox, was not tested).
- Phase: whether BEAT/BAR SYNC aligns the sequencer's beat or bar with the master's beat packets (only the tempo was
  checked).
- What the SP-16 does on the link as a sender beyond keepalives and the hello, for example when a real player
  requests something from it.
