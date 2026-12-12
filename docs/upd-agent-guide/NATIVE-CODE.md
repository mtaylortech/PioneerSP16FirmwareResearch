# Writing payload code that runs on the unit

What your added files can use on a 1.60 unit, and which ways of producing code
have been tested. Sources: U-F87, U-F97, U-F98, HF-F03, HF-F06, U-F60/U-F64
(method), [PAYLOAD.md](PAYLOAD.md).

## What is on the device

| Available at hook time | Status |
|---|---|
| BusyBox **1.20.2** (113 applet links), GNU **bash** | Static inventory (U-F87, HF-F03) |
| **python2.4** (launcher in `bin.sfs`, `libpython2.4` + stdlib in `lib.sfs`) | **Ran** from a boot hook in emulation (U-F97). Banner: `2.4.4 … [GCC 4.6.2 20110630 (prerelease)]` |
| `fw_printenv`/`fw_setenv`, `nanddump`, `ubiattach`, `amixer`/`aplay`, `aplaymidi`/`arecordmidi`, `gpio`, `bootmod`, `taskset` | Present (U-F87). Several of these can change persistent state or flash: avoid them in a payload unless that is the point of the experiment |
| 15 loadable kernel modules (`/lib/modules/3.0.101-2790-gc248ed7/`), `CONFIG_MODULES=y`, `MODVERSIONS=y` | Present (U-F87) |
| **No** compiler, linker, `make`, `python3`, `lua`, `timeout`, `nohup` | Confirmed absent from every image (HF-F06) |
| `/dev/fb0` (800×480 RGB565) writable from a hook | Static (HF-F05); drawing shown in emulation and, through the autoexec path, on a 1.5 unit (U-F100) |
| Hardware watchdog | Built in, but not armed at boot. Do **not** open `/dev/watchdog`: with `NOWAYOUT`, opening it arms a reset (U-F86) |

Shell scripts and Python 2.4 are the tested, lowest-friction way to write a
payload. Keep scripts POSIX/BusyBox-compatible (no bash-only syntax in
`#!/bin/sh` files).

## Native ARM binaries

The application and libraries are **ELF32 ARM EABI5, soft-float (armel)**,
`e_flags 0x05000002`, dynamic loader `/lib/ld-linux.so.3`, glibc **2.13**
(U-F87, HF-F03). A binary you add must match:

- ARM hard-float (`armhf`) or 64-bit (`aarch64`) binaries will not load.
- A binary dynamically linked against glibc newer than 2.13 will fail with
  missing symbol versions.

| Route | Status |
|---|---|
| Freestanding C (raw `svc #0` syscalls, no libc) compiled with clang `-target armv7a-linux-gnueabi`, made into an ELF by a small Python emitter | **Used in the research**, for an `LD_PRELOAD` shim in emulation only (U-F60, U-F64). The emitter is not published. |
| A conventional `arm-linux-gnueabi` (soft-float) GCC cross-toolchain with a glibc ≤ 2.13 sysroot | **Not tested.** The device's Python banner shows GCC 4.6.2, so it was probably built with a toolchain of that generation. The research did not locate or test a matching toolchain, and its records do not say whether Pioneer's GPL release includes one. |
| A fully **static** armel binary (for example against musl, or glibc with `-static`) | **Not tested.** Avoids the glibc-version problem; check `file` output for "ARM, EABI5 … statically linked" and keep it small (see below). |

If you get a toolchain working, please contribute its exact name and version,
build flags and a hello-world that ran in Gate C or on a unit.

## Size is the tightest constraint

The whole compressed application archive must stay at or under **4,561,658
bytes**. A deterministic zlib rebuild of the stock content leaves only **about
2.9 KB** of headroom ([PAYLOAD.md](PAYLOAD.md#compression-headroom)). In
practice:

- small scripts fit; most native binaries do not, unless you also shrink or
  remove something else;
- the builder measures the final compressed archive and refuses anything over
  the limit, so try your change rather than estimating it;
- raising the limit needs a kernel change (the read length is built into the
  kernel's initramfs). That is outside the tested layout.

A payload can also live **outside** the archive. The tested hook design copies
it from the internal eMMC (`/mnt/emmc`) into RAM and runs it from there (U-F90,
U-F95). The archive then carries only the hook line, and the payload can be any
size.

## Rules a startup payload must follow

From U-F86, U-F90, U-F95, U-F98 and HF H11:

1. Start it with **one guarded, backgrounded** line after the eMMC mount in
   `apl_start` (L233). If it runs in the foreground, it delays or blocks the
   application (about 29 s in the U-F98 control).
2. It must be a no-op when the payload is absent.
3. Copy it into RAM before running it if it comes from the eMMC, so nothing
   holds the eMMC open across the USB-storage-mode handover (U-F88/U-F90).
4. Log somewhere bounded. `/tmp` is a 10 MiB tmpfs, and on the unit
   `/dev/console` is the serial port, so you will not see console output
   without serial access.
5. Never open `/dev/watchdog`.
6. Remember that `/root/pdj` is re-extracted from flash on every boot. Live
   edits there do not persist (U-F84).

The worked example in
[`tools/upd/examples/startup-hook/`](../../tools/upd/examples/startup-hook/make_hook_inputs.py)
follows rules 1, 2, 4 and 5 and prints only to the console. Change its payload
before you test on hardware.
