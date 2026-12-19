# Henry Ford: crash collector and boot chooser (draft, 2026-12-17)

Steps 5 and 6 of the Henry Ford plan. Built with Pioneer's own compiler (Freescale GCC 4.6.2 /
glibc 2.13, the vetted copy in `/mnt/project-files/henry-ford/toolchain/`, SHA-256 `2deb9d74…8aa5477`),
linked static. First tested in an ARM VM; on 2026-12-18 the loader was installed on a 1.60 unit and the
v5 stick was run there (see "On the unit" below).

> Moved here from its own working folder (`HenryFordBootCrash`, last commit `03e9900`). Not included,
> per this repo's no-firmware rule: the built `out/` binaries (run `build.sh`), the test VM's fake
> `EP085_Main_R` (built by `test/build_vm.sh` from `test/fake_app.c`), and the local `build-loader/` and
> `build-stick*/` output, which contains `.UPD` packages. Paths in this README are relative to the
> original folder.

## What is here

| Path | What |
|---|---|
| `src/hf-boot.c` | The boot chooser screen (480 KB static binary). Ships on the stick, inside `autoexec.bin` |
| `src/hf-stackscan.c` | Crash backtrace helper (490 KB). Ships on the stick |
| `src/font8x8.h` | Public-domain 8×8 font (Daniel Hepper, from the IBM VGA font) |
| `payload/feature.sh` | Entry point of the Henry Ford stick payload |
| `payload/hf-crashd.sh` | The crash collector |
| `payload/HENRYFORD.CFG` | Example stick settings (plain file next to `autoexec.bin`) |
| `loader/hf-loader.sh` | The only thing that gets installed: 3.3 KB, 1.6 KB gzipped |
| `loader/apl_start.hook` | The one line added to `/root/pdj/apl_start` |
| `build.sh` | Builds `out/hf-boot` and `out/hf-stackscan` |
| `test/` | The cloud test rig: fake app, fake panel records, `vm_tests.sh` (27 checks), `build_vm.sh` |
| `test/RESULTS.md` | The passing run |
| `chooser-screen.png` | The chooser as drawn in the test VM |

## Step 5: crash collector

Runs from the stick (hot-plug today, or at boot once the loader is installed). `feature.sh` copies it
to `/tmp/hf-crash/bin` and starts one copy (a second hot-plug does not start another).

When the app crashes it saves, into RAM first and then to `HF-CRASH/crash-NNN/` on the stick:
`SIGSEGV.txt` (Pioneer's own report), `backtrace.txt`, `/var/log/messages*`, `dmesg`, `ps`, `free`,
`meminfo`, `mount`, the app's `maps`, `status` and per-thread `stat`/`wchan`, and a screen grab
(`fb0.rgb565`, 750 KB, turn off with `HF_CRASH_FB=0`). Every crash gets a new folder; nothing is
overwritten. If the stick is out or full, the crash waits in RAM and is copied when it's back.

Two cases:

- **Pioneer's handler caught it** (SIGSEGV, SIGBUS, SIGFPE, SIGILL). The collector waits until the
  handler has finished its own `reserve4` copy and frozen the app under `gdbserver` on port 2345, then
  runs `hf-stackscan`. The 3.0 kernel only lets the tracer read the app's memory, so hf-stackscan
  asks that gdbserver, using read-only requests, and then hangs up. gdbserver 7.2 then waits for the
  next connection with the app still frozen, as stock does, so you can still attach a debugger.
- **The app vanished without the handler** (abort, OOM killer, kill). Logs only; nothing is left
  to backtrace.

`backtrace.txt` finds the kernel's signal frame on the crashed thread's stack, so it gives the exact
crash PC, LR, registers and fault address, then the caller chain (stack words that point just after
a BL/BLX instruction). The app is not position-independent, so `EP085_Main_R @0x…` addresses can be
looked up directly in Ghidra.

It never touches `reserve4`, flash, `fw_setenv`, `/dev/watchdog` or `/proc/udev_usb*`.
Stop it with `touch /tmp/hf-crash/stop`.

## Step 6: boot chooser

**Why a loader is needed at all.** Tonight's cold-boot test on the unit showed the kernel sees a
stick about 5 s into boot, before udevd starts, and no udev event follows, so nothing mounts it and
autoexec never runs. Stock 1.60 has no other boot-time hook.

**Why the chooser lives on the stick.** The installed app archive has only about 2.5 KB to spare, so
the 480 KB chooser can't go there. The installed part is a 1.6 KB (gzipped) shell script (the H11 package had about 2.5 KB spare;
the real package build must measure it), and
everything else stays in the stick's encrypted `autoexec.bin`, so the trust model is unchanged: only
payloads encrypted with the unit's key ever run.

**The hook line**, added to `/root/pdj/apl_start` right after the boot logo is drawn
(`cat /root/pdj/PDJ_TORAIZ_LOGO.rgb565 > /dev/fb0`) and before the Ethernet reset and app start:

    [ -x /root/pdj/hf-loader.sh ] && /root/pdj/hf-loader.sh </dev/null >/dev/null 2>&1  # hf-boot-hook

It runs in the foreground on purpose (the app must wait for the choice), but the loader does its
work in a background child and its foreground part returns after 60 s at most, so even a stick
stuck in the kernel can't hold up the boot. If the file is missing, nothing happens. If the script
fails, only that child shell stops; apl_start goes on.

**What happens at power-on:**

1. No USB disk in `/sys/block` and nothing on USB port 1-1 (the stick port in Pioneer's udev
   rule): returns at once, no screen (about 50 ms in the VM, which has no USB bus). If port 1-1
   has a device but no disk yet, it waits up to 4 s for one.
2. A disk: mounts it at `/media/usb1/sda1` with the same options as Pioneer's udev rule (making
   its own device node if udev never did). A mount that takes over 4 s is given up; if it
   finishes later it's unmounted again. If the stick is already mounted, udev has probably run
   its autoexec already, so the loader does nothing (no second run).
3. No `HENRYFORD.CFG` plus `autoexec.bin` on it: unmounts it again, stock 1.60.
4. A Henry Ford stick: runs `autoexec.bin` through Pioneer's own `decrypt_autoexec.sh` with
   `HF_STAGE=boot`. The payload's `feature.sh` shows the chooser:

   ![chooser](chooser-screen.png)

   - **PAD 1**, a tap on the left half, or the push encoder on the left box: Henry Ford.
   - **PAD 2**, a tap on the right half, **BACK**, or the timeout (8 s by default): stock 1.60.
   - Turning the push encoder moves the highlight and pauses the countdown. Even then, it starts
     stock 1.60 after 27 s.
   - A pad or button already held at power-on is ignored (only a new press counts).
5. Henry Ford chosen: the crash collector starts and the stick stays mounted. Stock chosen: the
   loader unmounts the stick and the app starts as normal. The boot logo is put back either way.

The loader logs to `/tmp/hf-boot/` and appends to `HF-BOOT.LOG` on the stick.

**Time limits:** the loader's foreground part returns after 60 s at most, whatever happens. Inside
it: up to 4 s waiting for the disk, 4 s for the mount, 10 s for the payload to start, 40 s for a
choice; the chooser itself has a 30 s hard cap (alarm). When the loader returns it leaves a
marker, and a payload that only starts after that never opens the screen or the panel (it would
otherwise draw over the running app). A missing stick costs nothing.

**Settings** (`HENRYFORD.CFG`): `timeout`, `default` (stock or henryford), `label`, `touch`,
`touch_invert_x`, `touch_split`, `pad_threshold`.

## Tests (cloud ARM VM)

`test/build_vm.sh` then qemu-system-arm (`-M virt`, Cortex-A15, Ubuntu 6.8 armhf kernel, Ubuntu
busybox 1.36, virtio-scsi stick). 27 of 27 checks pass; see `test/RESULTS.md`. Covered: no stick,
plain stick, config without payload, timeout with device nodes missing, the log on the stick, every
input (pad 1, pad 2, BACK, tap left/right, encoder push, bad CRC, pad held at power-on), the
paused-encoder hard cap, a payload that never answers, the dispatcher marker, a real SIGSEGV
caught by a Pioneer-style handler and frozen under the vendor's own gdbserver 7.2 (exact crash
function and caller chain found, app still frozen and gdbserver listening again afterwards), a
second crash in a new folder, a crash while the stick is out (held in RAM, saved later), and a
second hot-plug not starting a second collector, an already-mounted stick not being run twice,
and a payload that starts after the loader gave up staying off the screen.

## Review

A fresh-context review found 3 high, 7 medium and 7 low issues. All were fixed and retested:
the late-payload guard, the 60 s foreground cap with the work in a background child, the classic
signal frame check (the 3.0 kernel never writes `uc_link` there), a lock so only one collector
runs, no double autoexec when the stick is already mounted, waiting for the partition after the
disk, undoing a late mount, searching for the signal frame upward from each thread's SP as well
as from the top of each stack, marking leftover frames, a 3 s wait before saving a "gone" crash
(so a normal power-off isn't saved as one), panel reads paced and deduplicated, a tap needing 40 ms,
the first 300 ms of panel records ignored, the panel timer restored as found, the `cpsr` offset
taken from the reply length, and `Hg` replies checked. `SIGSEGV.txt` can't be left over from an
earlier boot, since `/root/pdj` is unpacked into RAM at every boot.

## What the VM can't tell us (needs the unit)

- **Panel before the app.** Whether the panel MCU answers when hf-boot sets the driver up itself
  (it repeats the app's own setup ioctls and never sends an output frame). If it doesn't, the
  screen still works and the timeout still starts stock 1.60.
- **Touch calibration.** Touch is a raw 10-bit reading from the panel MCU. Whether left is low x is
  a guess; `touch_invert_x=1` flips it. Each tap's raw x is logged in `HF-BOOT.LOG`.
- **Pad threshold.** 150 (raw A/D reading) is a guess; the log helps tune it.
- **The real crash handler.** It uses `sa_handler` or `SA_SIGINFO`. Both of the 3.0 kernel's
  frame layouts are handled; only the `sa_handler` one was exercised (and the VM's kernel is 6.8). Whether the unit's gdbserver lists all threads (needs
  `libthread_db`) doesn't matter: the signal frame is found by searching every thread stack.
- **Kernel 3.0 vs 6.8.** The VM kernel is much newer. The 3.0 kernel should also report each
  thread's PC/SP in `/proc` (zero on 6.8); the tool uses it when it's there.
- **busybox 1.20.2** on the unit vs 1.36 in the VM. The scripts only use applets the unit's busybox
  has (checked against its applet list).
- The screen between the logo and the app, and the real `decrypt_autoexec.sh` (the VM uses a
  stand-in that takes a plain tar instead of the AES image).

## Not done (each needs Mike's go)

- Building the stick's `autoexec.bin` (`make_autoexec.py build --feature <payload dir>` on the Mac;
  the payload dir is `payload/feature.sh`, `payload/hf-crashd.sh`, `out/hf-boot`, `out/hf-stackscan`,
  about 1 MB, under the 4 MiB limit). It needs `mtools`, which the Mac's Linux VM doesn't have.
- Building the loader install package (`build_candidate.py --pdj-replace pdj/apl_start=… --pdj-add
  pdj/hf-loader.sh=…:0755`, as H11 did) and running it through Gates A to C.
- Anything on the unit.

## On the unit, 2026-12-18 (Mike's SP-16, 1.60)

- Loader package `build-loader/cand/hf-loader-a.UPD` (sha256 9130cf65…b7e779) installed with the official
  MODE + HOLD update: "Firmware update is complete", 1.60 -> 1.60. A plain boot with no stick is unchanged.
- Found on the unit: at power-on, Pioneer's udev rule mounts the stick and runs autoexec at about 6.5 s, before
  apl_start reaches the loader line. `feature.sh` now hands the stick back to the loader (unmounts it, the loader
  mounts it and shows the chooser). After a stock choice it mounts the stick again as Pioneer had it; without that
  the app hung at power-off with the USB light blinking. If the loader does not take the stick, the payload mounts it
  again and starts the collector, as on a hot-plug. Hot-plug runs save notes to `HF-DIAG/` on the stick.
- Stick `build-stick-v5/` (autoexec.bin sha256 ffde6478…): chooser shown and timed out to stock on 7 of 7 boots in a
  row; PAD 1 picked Henry Ford at 0.6 s, the collector started (found the app at 12.2 s); power-off normal after both
  choices. Two earlier boots (with older stick files) did not see the stick at all; not seen again on v5.
- Emulator suite: 30/30 (test/run31.log), new tests T23–T25 for the udev-first handoff, fallback and remount.
