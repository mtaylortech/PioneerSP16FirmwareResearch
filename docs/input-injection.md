# Synthetic control-panel input on a running SP-16 (firmware 1.60, RAM only)

A computer can **press buttons, hit pads, turn encoders, move knobs and tap the touchscreen** of a running stock
1.60 SP-16, while the real panel keeps working. It works by one hooked instruction and a 248-byte trampoline written
into the running application's memory through `/proc/<pid>/mem`, over the [netdbg](upd-agent-guide/NETDBG.md) root
shell. Nothing is flashed and no file on the unit changes; an application restart or a power cycle removes it. With
[screen capture](screen-capture.md) and the LED output frame, an agent can drive and watch a unit with nobody at it.

**Shown on a physical unit** (one 1.60 unit, 2026-12-16): about 25 install/revert cycles, no crash, the application
process and its 32 threads the same before and after. Findings `P-F78`–`P-F82` in the
[control-panel findings ledger](../research-notes/P-control-panel/findings-ledger.md#physical-unit-findings-2026-12-15).
Tools: [tools/inject/](../tools/inject/README.md). Read [DISCLAIMER.md](../DISCLAIMER.md) first.

Evidence labels on this page: **HW** = seen on the unit; **E** = in the Qiling emulator with the unchanged 1.60
application; **C** = read from the code (static); **L** = inferred. All addresses are 1.60 virtual addresses
(`EP085_Main_R`, SHA-256 `3d1392a6…5464`, image base `0x8000`).

- [1. What it can do, measured](#1-what-it-can-do-measured)
- [2. How it works](#2-how-it-works)
- [3. The bytes](#3-the-bytes)
- [4. Guards and revert](#4-guards-and-revert)
- [5. The touchscreen](#5-the-touchscreen)
- [6. Evidence](#6-evidence)
- [7. Limits and risks](#7-limits-and-risks)
- [8. What it was used for](#8-what-it-was-used-for)

## 1. What it can do, measured

| Control | How it is injected | Result on the unit |
|---|---|---|
| Buttons (all 37, by test-mode label or panel name) | the button's bit forced to 1, then to 0, then handed back to the panel | HOME, BACK, SHIFT, HOLD, PATTERN, STEP 1, SHIFT + another key: each acted as if pressed (HW) |
| Encoders 1–6 and the push encoder | one-shot delta applied to the walker's previous value (below) | each request gave exactly N detents, once (HW; E: +3 exactly once) |
| Pads 1–16 | max and min forced to a pressure value (≥ 60, the app's press gate), then handed back | PAD 1 in the emulator, identical to a real record (E); not used on the unit |
| DRIVE, MAIN OUT, HIGH PASS CUTOFF | the 10-bit value forced; on release the real knob position returns (a jump, by design) | identical to real records in the emulator (E); not used on the unit |
| Touchscreen | raw x/y in `0x2C`/`0x2E` from the inverted pixel mapping (§5) | two test taps landed on the exact pixel, a tap on the MIXER icon opened MIXER (HW) |

| Timing (HW, P-F78) | Value |
|---|---|
| Records through the hook | 333/s, the panel's normal rate (P-F56); every one CRC-valid and type 1 |
| Host write → applied by the trampoline | 2 ms |
| Press → LED change in the output frame | 7–19 ms (HOLD, 4 presses) |
| Install (cave, then hook, each read back) | 0.02 s |
| Revert (disarm, hook, 300 ms wait, cave, data) | 0.35 s |
| A tap → screen redrawn | mid-draw at 0.16 s, complete by 0.64 s (MIXER page); HOME redrawn 0.14 s after the press |

Disarmed, the hook is a pure pass-through: in 10 s the LED output frame did not change, and the real touch fields kept
their idle jitter (HW).

## 2. How it works

### Where the hook goes (C)

`UIThread::run` (`0x56d66c`, a FIFO-99 thread pinned to core 0) handles each panel record like this:

```
56d8d4  bl PanelMicon::read (0x385174)        raw 128 B into [UIThread+0xd8]
56d8e0  cmp r0, [r4,#0xdc] ; beq 56dcb8      full length only
56dcb8  mov r0,r4 ; ldr r1,[r4,#0xd8] ; add r2,sp,#24
56dcc4  bl 0x56d1b8          <- HOOK: converter (CRC check, big-endian -> native, 1023 - v on volumes 0 and 2, type == 1)
56dcc8  cmp r0,#0 ; beq ...  rejected -> back to epoll
56dcd0  trylock [r4+0x2f4] ; r0 = [r4+0x324] (UIInputManager) ; blx [vptr+8]  (0x55603c: r0 = [r0+8]; b walker 0x55767c)
```

The hook replaces the one word at `0x56dcc4` (`bl 0x56d1b8`) with `bl 0xb67c00`, the trampoline. The trampoline calls
the real converter first, so **the CRC check and the type test still run on the real record**, and then edits only the
converter's output, which is in native byte order and is the walker's input. No CRC has to be recomputed.

Why here and not at `read()`: after the converter the record is checked and in native order, so the injector can
override single bits or fields and leave every other byte as the real panel sent it. Analog values never jump, and
the real panel keeps working for every control that is not overridden, even while armed.

### The trampoline (`cave.s`, 248 bytes at `0xb67c00`, ARM mode)

```
push {r4-r8, lr}; r4 = out, r5 = UIThread*
r0 = converter(r0, r1, r2); if r0 == 0: return 0          (the unchanged reject path)
cnt_all++ ; uithread = r5
if armed == 0: return 1                                   (pass-through)
cnt_inj++
for 32 words: out[i] = (out[i] & ~mask[i]) | val[i]       (bit- and byte-granular override)
encoder pulses (below)
return 1
```

**Why the cave is safe (C, HW).** The application's `r-x` mapping is `0x8000`–`0xb68000`, but the text segment's file
size ends at `0xb67a88`. The rest of that last page maps file bytes that belong to the data segment; the program reads
those through its `rw` mapping (at `0xb6f000`), never through this one, and nothing executes there. The mapping is
private, so the `/proc/<pid>/mem` write breaks copy-on-write on that one page: **the file is not modified**. On the
unit the bytes there equalled the file's bytes before the write (HW).

**ARM, not Thumb.** The hook site is ARM code and the replaced instruction is an ARM `bl`, so the trampoline is ARM
mode and returns with `pop {…, pc}`. It calls the converter with `blx ip`.

**Instruction cache.** On this kernel (3.0.101, Cortex-A9 SMP) a `/proc/<pid>/mem` write to an executable mapping goes
through `copy_to_user_page`/`flush_ptrace_access`, which keeps the I-cache coherent; the earlier one-word code patch
ran at its next call (P-F76, [ramwrite.md](ramwrite.md#2-a-code-patch-the-magenta-playhead-p-f76)). The cave is written
and read back **before** the hook word, so the branch can never reach a half-written cave. The hook is one aligned
4-byte store: another core fetches either the old or the new instruction.

### The data area (`0xf6ee00`, 0x120 bytes)

The bss ends at `0xf6ec8c` (`_end`) and the heap (`brk`) starts at the next page, `0xf6f000`. `randomize_va_space` is
1 on the unit, so `brk` is not randomised. `0xf6ee00`–`0xf6ef20` is inside the mapping, below `brk`, unused, and read as
zeros on the unit (HW).

| Offset | Type | Written by | Meaning |
|---|---|---|---|
| `0x00` | u32 | host | armed (0 = pure pass-through) |
| `0x04` | u32 | cave | records accepted (every record) |
| `0x08` | u32 | cave | records modified (while armed) |
| `0x0c` | u8 × 7 | host | encoder request counters (wrapping): encoders 1–6, then the push encoder |
| `0x14` | u8 × 7 | cave | encoder done counters |
| `0x1c` | u32 | cave | `UIThread*` (the host reads the rx/tx buffers at `+0xd8`/`+0xe0` through it, P-F66) |
| `0x20` | u8 × 128 | host | mask, in the converted (native-order) record |
| `0xa0` | u8 × 128 | host | value, already masked |

### Encoders

Encoders send free-running counters, and the walker uses `delta = (s16)(new − previous)`, keeping the previous record
at `W+0x28` (`W = [UIInputManager+8]`, `memcpy(W+0x28, rec, 128)` at `0x557d6c`). Overriding the counter field would
give +N when set and −N when released, which is what a naive record injector does (the emulator's adapter did exactly
that, §6). Instead the trampoline **subtracts the pending delta from the walker's saved previous value**
(`W+0x58+2j` for field `0x30+2j`), so the next walk sees exactly +N once, and real turns keep working. It runs on
UIThread, the only thread that calls the walker, just before the walker, so there is no race. The host bumps a
wrapping byte counter (a one-byte write is atomic); the cave applies `(s8)(req − done)` and copies `req` to `done`.
Before it touches the walker object it checks that the receiver's vtable slot 2 is `0x55603c`.

### Buttons, pads and knobs (in the converted record)

- **Button:** mask the bit; value 1 = pressed. To release: value 0 for a few records, then clear the mask, so the
  application sees a clean release edge and then the real button again.
- **Pad i:** max at `0x06+2i` (u16, native) = pressure; min at `0x3F+2i` must be 60…`0xFFFE` (the press gate, P-F38).
  Release = clear the mask; the real idle values come back.
- **Knob:** `0x26`/`0x28`/`0x2A` are already the application's value (the converter's `1023 − v` is upstream). The
  override holds until released; then the real knob position returns.
- **Touch:** `0x2C`/`0x2E`, see §5.

## 3. The bytes

| Write | Address | Original | New |
|---|---|---|---|
| Hook | `0x56dcc4` | `3b fd ff eb` (`bl 0x56d1b8`) | `cd e7 17 eb` (`bl 0xb67c00`) |
| Trampoline | `0xb67c00`, 248 bytes | the application file's own bytes there (read from `/proc/<pid>/exe` by the agent, not published) | `cave.s`, below |
| Data | `0xf6ee00`, 0x120 bytes | all zero | written while installed; zeroed on revert |

The trampoline as assembled (`clang -target armv7a-none-eabi`; [`tools/inject/patch.json`](../tools/inject/patch.json)
holds the same bytes, and its test re-assembles `cave.s` and compares):

```
f0412de9 0240a0e1 0050a0e1 d8c09fe5 3cff2fe1 000050e3 3200000a d0609fe5
043096e5 013083e2 043086e5 1c5086e5 003096e5 000053e3 2a00000a 083096e5
013083e2 083086e5 201086e2 a02086e2 0430a0e1 2070a0e3 008093e5 04c091e4
0c80c8e1 04c092e4 0c8088e1 048083e4 017057e2 f7ffff1a 243395e5 000053e3
1800000a 00c093e5 08c09ce5 5c109fe5 01005ce1 1300001a 083093e5 000053e3
1000000a 583083e2 0070a0e3 0cc086e2 0710dce7 14c086e2 0720dce7 028051e0
0500000a 0710cce7 7880afe6 87c083e0 b020dce1 082042e0 b020cce1 017087e2
070057e3 f0ffff1a f081bde8 b8d15600 3c605500 00eef600
```

The last three words are the literal pool: the converter `0x56d1b8`, the expected vtable slot `0x55603c` and the data
area `0xf6ee00`.

## 4. Guards and revert

All in the unit-side agent ([`tools/inject/agent.py`](../tools/inject/agent.py), the unit's Python 2.4), which holds
`/proc/<pid>/mem` open and takes one-line commands over one SSH session. No ptrace, and the process is never stopped.

Before **install**, nothing is written unless all of these hold:
- the pid's executable path ends in `/EP085_Main_R`;
- the hook and the cave are inside the application's `r-x` mapping, and the data area inside an `rw` mapping, within one page;
- the hook word is `3bfdffeb`, the cave bytes equal the executable's bytes at that address, and the data area is all zero.

Order: cave (read back), then hook (read back). Writes to the data area are refused outside `0xf6ee00 + 0x120` and
whenever the hook is not installed.

**Revert:** armed = 0 and masks cleared; 50 ms; hook back to `3bfdffeb`; 300 ms (any thread inside the cave leaves it:
a pass takes microseconds); cave back to the file bytes; data zeroed. The agent reverts **by itself on stdin EOF**
(the host script died or SSH dropped), and **disarms** (pure pass-through, hook kept) after 60 s without a command.
The host library reverts on exit, on Ctrl-C and on SIGTERM/SIGHUP. Every session on the unit ended in
`clean orig orig zero` (hook, cave, data all original).

## 5. The touchscreen

Record fields `0x2C`/`0x2E` are the **touchscreen**, read by PANELCOM2's A/D inputs AD0/AD1 (P-F11). This settles
the open question of P-F63 ("what drives `UITouchPanel`"): the touch strip is on `/dev/cdc_spi2.0` (P-F62), and this
pair is the LCD's touch panel (HW: injected values became taps at the predicted pixels; C: `UITouchPanel::update`
`0x55d7b4`, called from the walker at `0x557a4c`). That the panel is resistive is *likely* (it is read through an A/D
converter, not a touch controller).

The `UITouchPanel` object is at `W + 0xc2c`. Its calibration, read live from the object on the unit (HW):

| Field (object offset) | Value |
|---|---|
| `cx`, `cy` (`+0x38`, `+0x3c`) | 940, 87 |
| `sx`, `sy` (`+0x58`, `+0x5c`, float) | 0.82949, 0.51990 |
| valid raw x (`+0x50`…`+0x48`) | 45 … 967 |
| valid raw y (`+0x4c`…`+0x54`) | 45 … 908 |
| tolerance (`+0x24`) | 32 |

The application maps raw values to screen pixels (800 × 480, origin top left) as (C, `0x55d958`–`0x55d9b4`):

```
px = round((cx - x) * sx) + 40
py = round((y - cy) * sy) + 29
```

So x runs right to left and y top to bottom. A touch counts only when x and y are inside the valid range, and only
after **4 stable records** (about 12 ms). The idle values of 1–8 seen on the unit (P-F63) are below the valid range,
which is why they never produced a touch. `inject.touch(px, py)` inverts the mapping, holds the values for a little
over the 4 records, and hands the fields back. With these constants, raw (506, 54) gave pixel (400, 12) and raw
(265, 147) gave (600, 60), both exactly as reported by the application (HW). The reachable area is about x 18–782,
y 7–456 (L, computed from the valid range): the outermost pixels of the screen cannot be touched this way.
`0x03FF`/`0x03FF` (1023, 1023), which the input jammer writes as "no touch"
([input-record.md](control-panel/input-record.md#input-interceptors)), is outside both valid ranges, as a "no touch"
value should be (C). Finding P-F80.

Read your own unit's calibration with `Injector.touch_params()` rather than trusting these constants: they come from
one unit.

## 6. Evidence

| What | Label | Result |
|---|---|---|
| Emulator equivalence (P-F79) | E | The same hook and cave bytes on the emulated 1.60 application ([control-panel/emulation.md](control-panel/emulation.md)), with neutral records plus the stimulus written to the data area, against the harness feeding stimulus records directly. PLAY, HOLD, STEP 1, pad 0, MAIN OUT and DRIVE gave **identical** control and observer events (14/14/14/7/10/10). Encoder 1 +3: the patch gave +3 once; the record adapter gave +3 and then −3 when its record returned to neutral. The cave ran 85 times for 85 records with no fault. Under Qiling the cave area read as zeros (Qiling maps the text segment only to its file size), so the emulator run accepted zeros there; the unit had the file bytes |
| Read-only checks before the first write | HW | exe path, hook `3bfdffeb`, cave = file bytes, data all zero, vtable slot 2 = `0x55603c`, `[heap]` starting right after the data mapping |
| Disarmed, 10 s | HW | 333 records/s through the cave, all CRC-valid type 1; output frame unchanged; 32 threads in R/S |
| Harmless press test | HW | a tap on the inert title bar at (400, 12) reported by the application at exactly (400, 12); a tap on the MIXER icon at (600, 60) opened HOME › MIXER; HOME returned to HOME; LED frame identical before and after |
| Press round trip | HW | HOLD press → LED bit change 7–19 ms (4 presses; HOLD ends as it started) |
| Repeated use (P-F78) | HW | about 25 install/revert cycles in one session; same pid and thread count throughout; no watchdog, no crash |

The raw logs and screenshots are not published (they hold unit-specific process data and screens of one owner's
project); the conclusions are in the ledger entries.

## 7. Limits and risks

- **Firmware 1.60 only.** Every address is 1.60's. On any other build the byte guards refuse to install; do not edit
  the addresses without re-deriving them from that build.
- **It drives the real instrument.** A synthetic press does what a finger would, including saving, deleting, MODE and
  the update entry. Plan the undo of every setting you change before you press anything, and never send SHIFT/MODE
  combinations you have not looked up ([upd-agent-guide](upd-agent-guide/README.md) describes the vendor's update entry).
- **A thread inside the cave during revert:** covered by the 300 ms wait between restoring the hook and the cave.
- **Input interceptors** (`UiInputJammer`) run after the trampoline in the walker, so the application's own input
  blocking still applies to injected input.
- **A stuck press if the host dies:** the agent reverts on EOF and disarms after 60 s idle. A power cycle removes
  everything.
- **Knob overrides jump** back to the physical knob on release. Pad velocity is the raw A/D peak; the application
  applies the pad calibration.
- **Not covered:** the touch strip (`/dev/cdc_spi2.0`, P-F62) and the low-pass knobs (not in the record, P-F71) cannot
  be injected this way.

## 8. What it was used for

Run hands-off on 2026-12-16, with nobody at the unit (findings in the
[effects ledger](../research-notes/F-effects/findings-ledger.md#physical-unit-findings-2026-12-16) and the
[control-panel ledger](../research-notes/P-control-panel/findings-ledger.md#physical-unit-findings-2026-12-15)):

- **FX select popup** contents per context (F214, answers H066/H019): Insert lists NONE, CHORUS, FLANGER, 2 BAND EQ,
  FILTER, DELAY, LO-FI, COMPRESSOR, DISTORTION, PHASER, DUCKER; Send and Master list NONE, DELAY, REVERB, CHORUS,
  FLANGER, 2 BAND EQ, FILTER, LO-FI, COMPRESSOR, DISTORTION, PHASER. The eight names without a DSP class never appear.
- **SHIFT + encoder** (F215, H092): PITCH steps 1.0 plain and 0.1 with SHIFT; VOLUME and PAN step 1 either way.
- **SHIFT + STEP 1** and the SHIFT+PATTERN mode (P-F81), and the three LEDs that never changed (P-F82).
- **Effect knobs** (F216–F221, later the same day): every Insert and Send effect page, its encoder labels, ranges,
  SHIFT and coarse steps, SYNC lists and enum lists, read off the screen and turned back
  ([parameters.md → Measured on a unit](effects/parameters.md#measured-on-a-unit)). It also showed an encoder
  acceleration: with SHIFT held (the only case tried), an injected record with two or more detents arriving within
  about 30 ms of the previous one is multiplied (F219), so **space large encoder deltas** (≥ 1 s apart worked) when a value must land exactly.
- **Pads 6–8, 10–12, 14–16** (P-F83): each hit selects its own track. The touch strip is not reachable by this hook.

How an agent runs such a session step by step:
[NETDBG.md → Driving a unit hands-off](upd-agent-guide/NETDBG.md#driving-a-unit-hands-off).
