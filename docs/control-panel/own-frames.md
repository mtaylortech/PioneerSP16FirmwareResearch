# Driving the panel LEDs with our own frames (firmware 1.60)

Part of [Control panel protocol in firmware 1.60](README.md). Labels and finding IDs are explained there.

Review item 1.7: stop the stock application, send our own output frame to the panel MCUs, and hand the panel back.
This page records how that is done safely on a unit, what the code says before anything is sent, and what one
physical unit did.

## How the application is stopped, and why not by killing it

| Option | What happens (static, 1.60 `EP085_Main_R`) | Verdict |
|---|---|---|
| `SIGTERM` / `SIGINT` | No handler. The application installs handlers only with `signal()` at `0x56e790`–`0x56e864` (SIGSEGV, SIGBUS, SIGFPE, SIGILL → `0x56e3d4`, the crash handler) and at `0x627880` (the six signals listed at `0xaab100`: SIGFPE, SIGILL, SIGSEGV, SIGBUS, SIGABRT, SIGSYS → `0x61b280`, which calls a stored callback and then `kill(getpid(), SIGKILL)`). The other `sigaction` calls (`0x50a4f8`–`0x50a60c`) are inside a `system()`-style helper and only touch SIGINT/SIGQUIT around a child. So SIGTERM ends the process at once: no exit code, no settings save, **and the open project's unsaved edits are lost** | Works, but loses RAM state, and the restart is not the boot-time one (below) |
| `SIGSEGV`, `SIGABRT`, … | The crash handler writes `SIGSEGV.txt` and **reformats the `reserve4` NAND partition** ([NETDBG.md](../upd-agent-guide/NETDBG.md)) | **Never** |
| `SIGSTOP` … `SIGCONT` | Every thread freezes; nothing runs, nothing is written; `SIGCONT` resumes it where it was. Seen on this unit on 2026-12-15 after an accidental 1.5-minute stop: pads, screen and sound came back | **Used** |

Restarting after a real exit is not the same as at boot: `apl_start` sets IRQ and thread affinity, the RT throttle and
other things before it starts `/root/pdj/EP085_Main_R &`, and nothing respawns the application (not in `inittab`).
A freeze avoids all of that. If the application ever did exit, the clean way back is a power cycle.

**The panel driver keeps the application's set-up while it is frozen** (GPL `subucom_spi.c`): word size, record
length and the polling timer are per device, not per open file; `release()` does not stop the timer (the call is
`#if 0`); `open()` only counts users. The driver keeps the last frame passed to `SUBUCOM_IOC_MESSAGE` and re-sends it on
every transfer. So our tool opens `/dev/subucom_spi0.1`, issues **only** `SUBUCOM_IOC_MESSAGE(1)` and `read()`, and
changes no driver setting. When the application is continued, its next frame (~15 ms) replaces ours.

## Recovery plan (written before anything was sent)

1. Before the freeze, a detached `sleep 300; kill -CONT <pid>` is started on the unit, so the application resumes by
   itself even if the computer, the script or the cable fails.
2. The session script sends `SIGCONT` in a `finally` block and then checks that no thread is left in state `T`.
3. Byte 0 of every frame is 2, checked on the computer and again on the unit; the unit-side tool also refuses to send
   unless every application thread is stopped (no fight with the application over the Tx buffer).
4. If the panel or the application is not right afterwards: **power-cycle the unit.** Nothing in the session touches
   NAND, eMMC, `/root/data` or the U-Boot environment, so a power cycle restores the unit as it was at boot. It also
   clears the panel MCUs (below).

## Which reset clears the update-mode latch (static)

The latch `0x137F` in PANELCOM2 is in **`.data`**, not in `.bss`: its reset value 0 is copied from ROM
(`0xc0870`+9) by the start-up code on every reset, while the `.bss` clear (`SSTR` at `0xc08a0`) covers only
`0xEAE`–`0x1375`. So **any reset of PANELCOM2 that runs its start-up code clears the latch** (power-on, the reset pin,
or the MCU's own watchdog), and nothing else does (its only writer is `0xc2e74`, which sets it).

What can reset PANELCOM2 on a running unit:

- **The main CPU cannot, as far as anything shows.** The panel driver requests only the two XREADY inputs
  (`gpio-158`/`gpio-159`) and has no reset ioctl; the unit's claimed GPIOs (`/sys/kernel/debug/gpio`, read on
  2026-12-16) include no MCU reset line; the application never resets the MCUs; and the 1.60 updater's `0xf8` reset
  command resets PANELCOM1 but not PANELCOM2 (updater finding F44). An unclaimed pad wired to the MCU reset cannot be
  ruled out without the board file or schematic (*guess* that there is none).
- **PANELCOM2 does not reset itself** after a latch: its host-link watchdog (state 2) only re-arms the link.
- **A power cycle does.** It is the only known way, so it is the recovery for a latched panel.

This is why nothing here sends byte 0 ≥ `0xF0`, and why the latch itself was not tried on the unit.

## What PANELCOM1 does with `0x66`, `0x67`, `0x68` and `0x6E` (static, before the unit)

Read from the PANELCOM1 1.60 listing of the earlier MCU work (Ghidra, `M16C/60`; flat-image addresses). The link
receive interrupt `0xc437a` handles every frame with byte 0 below `0xF0`:

| Byte | Where it goes | What reads it | Prediction |
|---|---|---|---|
| `0x66` b0 | `0xc54e8`: 0 → set P7.5, `0x20BE`=0; 1 → clear P7.5, `0x20BE`=1 | the link header `0xc403a` sends `0x20BE` back, so it appears as **input `0x3E` b0** | the echo is machine-checkable; what P7.5 drives is not known (hard mute is a *guess*) |
| `0x67` b0 | `0xc443d`/`0xc4442`: `0x2093` := 1 if `0x67`==1, else 0 | the PANELCOM1 state machine `0xc4796` (getter `0xc1478`): with `0x2093` set it clears `0x2098`/`0x2090`, resets its state word `0x12F2` to 0 and returns 3 | a **state change in PANELCOM1**. In the app, `0x67`=1 goes with the log line "transition Standby!", so this is most likely the panel's standby request. Not traced further |
| `0x68` b0 | `0xc444e`/`0xc445b`: `0x12F8` := 1 if `0x68`==1, else 0 | the same state machine (getter `0xc4962`), same exits | as `0x67`; the app sets it only when the element behind `0x67` is missing |
| `0x6E` | unpack `0xc54a3` → `0x20BF` | only the single-LED driver `0xc5664` (not the RGB drivers): 4 → (75, 3), 3 → (37, 2), 2 → (25, 1), 1 → (18, 1); **any other value, 0 included, is treated as 4**. The pair sets the period of a tick counter (`0x12FC`) and the tick at which the LEDs whose second bit is set are switched | `0x6E` changes the **single LEDs only** (most likely how the dimmed, second-bit LEDs look), not the pads or step keys; 0 looks like 4 |

Because `0x67`/`0x68` move PANELCOM1 out of its normal state and what that state does to the panel is not traced,
**they were left out of the unit session.** Trying them needs the standby path traced first, with a power cycle as
the fallback.

## Tools

- [`tools/netdbg/mac/led_unit.py`](../../tools/netdbg/mac/led_unit.py) — runs on the unit (python 2.4, script on
  stdin). `send` passes one frame and reads input records for a while; `strip` reads `/dev/cdc_spi2.0`; `appframe`
  reads the application's current frame from `/proc/<pid>/mem`. Both device commands refuse to run unless the
  application is fully stopped; `send` refuses any byte 0 other than 2.
- [`tools/netdbg/mac/led_session.py`](../../tools/netdbg/mac/led_session.py) — runs on the computer: preflight, the
  auto-resume, `SIGSTOP`, a timed list of frames, `SIGCONT`, postflight. Each step lights STEP *n* white as a step
  counter, so whoever watches the panel can say what they saw at each step. `--plan echo` is the unattended variant:
  the application's own frame with only `0x66` b0 changed, checked through the input echo, ~20 s frozen, auto-resume
  after 60 s. `--dry-run` prints the frames.

## Results on the unit

### Unattended echo test (2026-12-16, 15:54 UTC)

`led_session.py --plan echo`, one 1.60 unit, application pid 1717 (19 h 49 min up), nobody at the panel. Log kept
outside the repository (`SP16NetDebug/led-frames/20261216T155451Z-led-session/`).

- **Freeze.** `SIGSTOP` at 15:54:53 put all 32 threads in state `T`; `SIGCONT` at 15:55:14 (21 s later) brought them
  back. The auto-resume armed on the unit was not needed and was cancelled.
- **Our frames were accepted.** Three frames sent with `SUBUCOM_IOC_MESSAGE(1)` from our own process: the application's
  last frame as it was, then the same frame with `0x66` b0 = 1, then with `0x66` b0 = 0, 6 s each. 6,005 input records
  were read meanwhile, every one CRC-valid type 1.
- **The frame reached PANELCOM1.** Input `0x3E` b0 was 0 throughout step 1, became **1 on the 5th record** (~12 ms) after
  the `0x66` = 1 frame and stayed 1 (1,991 of 1,995 records; the first 4 are the turn-around), and went back to 0 on the
  5th record after the `0x66` = 0 frame. This is the path app → `subucom_spi0.1` → PANELCOM2 → link → PANELCOM1
  `0xc54e8` → `0x20BE` → link header → PANELCOM2 report, closed end to end on hardware with a frame the application
  did not write. Before this it was static only (P-F21, P-F29).
- **The application recovered.** Same pid, no thread left stopped, UIThread waking 403 times a second (about 400 is
  normal: 333 records + 66 frames), and its output frame after the test was byte-identical to the one before.
- What P7.5 does on the board (the `0x66` pin) is still unknown: nobody was there to see or hear it, and the audio
  engine was frozen anyway.

### Attended session

Run on 2026-12-16 at 19:30 UTC (`led_session.py --plan full`, same pid 1717). The app was frozen for 99 s
(19:30:13–19:31:52); 12 steps; every frame was accepted, and all ~27,000 input records read meanwhile were CRC-valid.
The `0x66` echo repeated (input `0x3E` b0 went to 1 five records after step 9 and back to 0 after step 10). After
`SIGCONT` the application's frame was byte-identical to before and UIThread woke 403 times a second.

- **Touch strip (step 12): no message** on `/dev/cdc_spi2.0` in 17 s. Whether the strip was touched in that window is
  not confirmed, so this is not yet a result.
- **What the panel showed** (pads, second bits, `0x6E` levels): *waiting for the owner's report.*
