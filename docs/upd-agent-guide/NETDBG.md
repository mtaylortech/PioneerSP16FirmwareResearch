# netdbg: root SSH on a running SP-16, from a USB stick, without flashing

`netdbg` is a feature for the stock USB-stick autoexec route ([AUTOEXEC.md](AUTOEXEC.md)). Hot-plug the stick into a
running SP-16 with an Ethernet cable in its **LINK** port, and a few seconds later your computer can log in as
**root** over SSH. Nothing is written to flash: the SSH server, your public key, the host key and the extra network
address are in RAM, and a power cycle removes them.

**It works on a physical firmware 1.60 unit.** On 2026-12-15, a stick made on a Mac with
[`tools/netdbg/make_netdbg.py`](../../tools/netdbg/make_netdbg.py) gave a root shell on one owner's 1.60 unit. That
shell was then used to take a read-only backup of all 16 NAND partitions, to record the control panel and the touch
strip ([control-panel/real-unit.md](../control-panel/real-unit.md)), and to study Pro DJ Link
([prodjlink.md](../prodjlink.md)). This is the first time custom code has run on a 1.60 unit in this project's
records; before that, the only physical run was a splash screen on a 1.5 unit (U-F100).

How to use it: [`tools/netdbg/README.md`](../../tools/netdbg/README.md). This page gives the evidence, the scope of
each claim, the safety rules, and the backup recipe.

## Status

| Question | Answer | Scope |
|---|---|---|
| Does a host-built `autoexec.bin` (dosfstools + mtools, `make_autoexec.py`) mount and run on a unit? | **Yes.** The dispatcher wrote `HF2_SLOT_MARKER.txt` with the build's nonce and `uid=0`, and the feature ran, in all five runs | Physical, one 1.60 unit, 2026-12-15. Also emulated, 1.60 kernel |
| Does SSH come up and accept the key? | **Yes:** `uid=0(root)`, kernel `3.0.101-2790-gc248ed7`, BusyBox `ash`, `dropbear` on port 22 | Physical (run 4, and run 5 with the published build) and emulated |
| Are passwords refused? Another key? No key? | **Refused** (`Permission denied (publickey)`); the server only offers `publickey` | Emulated (all three); physical: only the right key was used |
| Time from hot-plug to SSH | The dispatcher starts the feature at once. The RSA-2048 host key takes **1.9–5.6 s** on the unit, and `dropbear` listens **2–6 s** after the feature starts | Physical (four logged runs); emulated 2.1–4.1 s |
| Does it change the unit? | No writes to NAND, eMMC or `/root/data` by the tool. `/` (and so `/root`), `/tmp`, `/etc` and `/var` are tmpfs on 1.60, so the files it makes vanish at power-off | Static (mount table read on the unit); emulated (`/root/data` stand-in and `/proc/diskstats` unchanged) |
| Does the stick run if it is in at power-on? | **Not tested on 1.60.** In every real-unit run the stick was hot-plugged after the normal screen showed (owner). U-F100 (1.5) says a cold boot with the stick in does not run it. Plug it in after the normal screen shows | Physical (hot-plug only) |
| Uptime at the start | In three runs the dispatcher logged a kernel uptime of only 6.8–11.7 s at the start (26 s in run 5), although the stick was plugged in after the normal screen. Why the uptime is that low is not explained (a fast boot to the UI, or an uptime that does not count from power-on) | Physical, open |
| SFTP | Not available: 1.60 has no `sftp-server`. `scp -O` works both ways | Emulated |

## What happened on the real unit (2026-12-15)

| Run | What was done | Result |
|---|---|---|
| 1 | First stick (v1 feature) | Marker, `uid=0`, log: host key made, `dropbear` started at 9.3 s. The computer could not connect, and neither end showed an Ethernet link light |
| 2 | v2 stick hot-plugged later without a power cycle (uptime 883 s) | The dispatcher ran, but the v1 copy was still running, so the one-copy guard only refreshed the status files |
| 3 | v2 feature with Ethernet diagnostics (what `NETDBG_DIAG` now does) | `dropbear` up at 17.7 s, but `netdiag.txt` showed **`eth0 carrier: 0` for the whole minute**, also after a PHY reset pulse: no Ethernet link at all |
| 4 | Owner swapped the **Ethernet cable**, power-cycled, waited ~30 s, hot-plugged | **SSH as root worked** (`uid=0(root)`, uptime 59 s). The unit's own Pro DJ Link address (169.254.x.x/16) and the netdbg alias `10.16.16.2/24` were both on `eth0`, link 100 Mb/s full duplex |
| 5 | **The published build**: `make_netdbg.py` and `feature.sh` exactly as in this repository, the owner's key, no flag files. Power on, main screen, hot-plug | Worked first time. Feature started at uptime 26.3 s, `dropbear` listening at 28.2 s (host key 1.9 s). Login as root with `mac/ssh_config.example`; `status.txt` fingerprint equal to the one the client was offered; interactive PATH includes `/sbin`; `sp16ssh` finds `ifconfig` and `nanddump`; listening ports only 22 and the application's own 6000; no `telnetd`; no `netdiag.txt` (no flag); all application threads running or sleeping |

So the failure of runs 1–3 was **the cable**, not the payload. That is why the published feature keeps the Ethernet
diagnostics, as an opt-in flag file.

## What the published feature does

[`tools/netdbg/feature/feature.sh`](../../tools/netdbg/feature/feature.sh), started by the stock dispatcher, detached,
from a RAM copy (`/tmp/hf2`):

1. One copy at a time (`/tmp/netdbg/loop.pid`). A second hot-plug only refreshes the status files.
2. Installs your `authorized_keys` as `/root/.ssh/authorized_keys` (mode 600, directories not group/world-writable,
   which `dropbear` insists on).
3. Adds `export PATH=/sbin:/usr/sbin:…` to `/root/.profile` (RAM), so interactive logins find `ifconfig` and friends.
4. Mounts `devpts` if needed, so interactive shells get a pty.
5. Makes an RSA-2048 host key in `/tmp/netdbg` (new every boot).
6. Brings `eth0` up and adds the alias `eth0:1` = `10.16.16.2/24`, leaving the application's own link-local address
   alone. Starts `dropbear -s` (public key only, no passwords) on port 22.
7. Writes `NETDBG/netdbg.log` and `NETDBG/status.txt` (addresses, listening ports, host-key fingerprint) to the stick.
8. Every 10 s, re-adds the alias and restarts `dropbear` if either went away, until `/tmp/netdbg/stop` exists.

Optional, only with flag files on the stick: `NETDBG_DIAG` records carrier, speed, duplex, PHY id, counters and
kernel messages to `NETDBG/netdiag.txt` every 10 s for a minute; `NETDBG_PHYRESET` (with `NETDBG_DIAG`) also pulses
the PHY reset line once if there is still no carrier after 60 s.

Changes from the version run on the unit: the diagnostics and the PHY reset became opt-in; the unauthenticated
telnet fallback (opt-in, bound to the alias address) was **removed**, because this repository should not ship a
passwordless root shell in any form; `status.txt` now prints the host-key fingerprint (it printed an empty line);
`/root/.profile` gets the PATH. These changes were tested in emulation (below) and then on the unit (run 5).

## Evidence

| What | Scope | Notes |
|---|---|---|
| Real-unit runs 1–5 | Physical, one 1.60 unit | Stick logs (`HF2_SLOT.log`, `HF2_SLOT_MARKER.txt`, `NETDBG/`), the run-4 login transcript, owner reports. Not published: they contain the unit's MAC address and host keys |
| v1/v2 feature in emulation | Emulated | QEMU `sabrelite`, the device's 1.60 kernel, the full 1.60 root filesystem, the **unmodified** udev rule-L10 command and `decrypt_autoexec.sh`. A host-built and a device-built image both ran; SSH, pty, `scp -O`, `cat` transfers and all three negative logins were checked. A user-space Ethernet bridge played the computer on the emulated ENET. The SP-16 application itself was not running |
| Published feature in emulation (2026-12-15) | Emulated | The same harness, `--full-rootfs`, with this `feature.sh` built by `make_netdbg.py` and a throwaway key. Host-built image: port 22 listening 4.1 s after the plug; in-emulator build with `NETDBG_DIAG` on the stick: 3.1 s. Both: login as root, `scp -O` both ways, password/other key/no key refused, the host-key fingerprint in `status.txt`, `/root/.profile` giving `/sbin/ifconfig` in a login shell; `netdiag.txt` written only with the flag; no writes to the `/root/data` stand-in or the eMMC |
| Firmware-free tests | Host | `python3 -m unittest discover -s tools/netdbg/tests`: `sh -n`, no flash tools in the script, key refusals, and a deterministic build with a random test key |

A note on the emulation: the trimmed root filesystem that the older autoexec harness ships lacks `libz.so.1`,
`dropbearkey` and `scp`, so `dropbear` fails there with `libz.so.1: cannot open shared object file`. That is an
artefact of the trimmed image; the full 1.60 root filesystem has them, and so does the unit.

## Safety

- **Direct cable only.** The unit answers root SSH on every address of `eth0`, including its Pro DJ Link
  link-local address. Do not connect it to a shared network while netdbg runs.
- **Host-key checking is off** in the example config, because the key changes at every boot. That is acceptable on a
  direct cable and not elsewhere.
- **Refusal of passwords and of other keys was checked only in the emulator.** On the unit only the right key was
  used ([Status](#status)). Until a unit is seen to refuse them, treat it as open to anyone who can reach its
  port 22, and power-cycle it when you finish.
- **Some tools here change the running application** (in RAM; flash only if the change crashes it, see the next
  point): [`tools/ramwrite/`](../../tools/ramwrite/README.md)
  writes its memory (tempo, one-word code patches; [ramwrite.md](../ramwrite.md)), the input hook of
  [input-injection.md](../input-injection.md) patches its code, and `fakecdj.py --status` changes the unit's tempo
  over Pro DJ Link ([prodjlink.md](../prodjlink.md)). A restart of the application or a power cycle undoes them.
  Run them only on purpose, with the undo planned first.
- **If the application crashes, it writes NAND.** `EP085_Main_R` 1.60 has its own fault handler (its strings, in
  order): it writes `/root/pdj/SIGSEGV.txt`, runs `format_ubifs reserve4 /dev/mtd12`, which erases and reformats the
  8 MiB `reserve4` partition ([system-survey.md](../system-survey.md)), mounts it, copies `SIGSEGV.txt`, `app.rev`,
  `/var/log/messages*`, `dmesg`, `mount`, `ps` and `free` output and a screen dump (`/dev/fb0`) into it, unmounts it,
  and then starts `/root/pdj/gdbserver` on `localhost:2345` attached to the crashed process. That write survives a
  power cycle. It stays inside a partition set aside for crash dumps, so it is probably harmless, but a wrong
  `ramwrite` address or a bad hook, which [ramwrite.md](../ramwrite.md) warns can crash the application, does leave a
  mark on flash. In the 1.50 board emulator every boot took this path and stopped only because the VM had no `mtd12`
  ([E1 note](../../research-notes/E1-board-emulator/original-rootfs-control-150-20261011.md)). SIGSEGV is named in
  the handler's strings; the names SIGABRT and SIGBUS sit next to it, so other fatal signals may take the same path.
  Found statically and in emulation; not seen on a unit.
- **Do not run** `nandwrite`, `flash_erase`, `flash_eraseall`, `ubiformat`, `ubimkvol`, `ubirmvol`, `ubiupdatevol`,
  `fw_setenv`, `mtd_debug write/erase`, `dd of=/dev/mtd*` / `of=/dev/mmcblk*`, or anything that writes under
  `/root/data` (settings, UBIFS on NAND) or `/mnt/emmc` (samples). Do not open `/dev/watchdog`. Keep temporary
  files in `/tmp` small (it is a 10 MB tmpfs shared with the system).
- **`strace -f -p <app pid>` froze the instrument.** On 2026-12-15, `strace -f` with several `-p` options on
  `EP085_Main_R` (`strace` 4.5.x on the unit) left **all 32 threads in state `T` (stopped)** after `strace` was
  interrupted. Pads, screen and sound stopped for about a minute and a half until `kill -CONT <pid>`. Nothing was
  damaged; the application carried on normally after `SIGCONT`. Trace single threads (`strace -p <tid>`, never
  `-f`), stop `strace` with `SIGINT`, and afterwards check `grep State /proc/<pid>/task/*/status`.
  [`panel_capture.sh`](../../tools/netdbg/mac/panel_capture.sh) does all of this and sends `SIGCONT` if a thread was
  left stopped.
- **If the SSH link drops while `strace` is attached** (cable pulled, computer asleep, `ssh` killed), do not assume
  the clean-up ran: `panel_capture.sh` runs it in the same remote session. This case has not been tried on a unit.
  Reconnect and check at once: stop any `strace` still running (`kill -INT $(pidof strace)`), then
  `grep State /proc/$(pidof EP085_Main_R)/task/*/status`, and if any thread shows `T (stopped)`,
  `kill -CONT $(pidof EP085_Main_R)`. If you cannot reconnect, a power cycle clears it.
- **`nanddump -f -` writes a file named `-`.** BusyBox-era `nanddump` does not treat `-` as stdout; it wrote a 1 MB
  file `/root/-` (RAM). `-f /dev/stdout` is no better if `/dev/stdout` does not exist: it creates a regular file
  there. Stream through a FIFO, as below.
- A power cycle undoes everything netdbg did, unless the application crashed (see above).

### If you ran one of the forbidden commands anyway

None of this has been tried, so it is caution, not a tested recovery.

- **Keep the unit powered and the SSH session open** (unless you opened `/dev/watchdog`, below). A RAM change
  vanishes at power-off; a flash change does not, and the next boot is when a damaged boot loader, environment or
  kernel would show.
- **Run nothing else that writes.** Write down exactly what ran, with its arguments and output.
- **Read, without writing, what may have changed:** `cat /proc/mtd`, `fw_printenv` (compare with the values in
  [system-survey.md](../system-survey.md#boot-u-boot-environment-and-kernel-banks)), and for a NAND partition a
  `nanddump` of it compared with your backup from the recipe below.
- **If you opened `/dev/watchdog`**, the kernel is built with `NOWAYOUT`, so expect a reset when it is not fed, and
  you cannot keep the unit up. The reset is unclean, like a power cut: RAM state is lost and the UBIFS volumes are
  recovered at the next mount, which [system-survey.md](../system-survey.md) shows is normal on this unit.
- **If you stopped or killed `EP085_Main_R`**, nothing in this project restarts it: statically it is started once at
  boot (`rc.local` → `/root/pdj/apl_start`). A power cycle brings it back. If it **crashed** instead, its own
  handler has already rewritten `reserve4` and left `gdbserver` holding the process (see Safety above).
- **There is no tested restore.** Writing a backup image back to NAND has never been tried. The untested recipes,
  with the bad blocks, ECC and OOB a restore meets, are in [RESTORE.md](RESTORE.md). Read it and
  [RECOVERY.md](RECOVERY.md) before you power off: a damaged U-Boot environment, for example, cannot be repaired
  by the USB updater and needs a U-Boot prompt.

## Read-only flash backup (recipe)

This is how the 2026-12-15 backup was taken: every NAND partition read on the unit and streamed to the computer,
with nothing stored on the unit, and checked with MD5 on both sides. It took about 9 minutes; the 256 MB whole-chip
read ran at about 4 MB/s. **The resulting files are firmware plus your unit's own data (settings, MAC address,
bootloader environment): keep them private, never commit them here** ([CONTRIBUTING.md](../../CONTRIBUTING.md)).

Log in, list the partitions, then for each partition `n` = 0…15 take an MD5 on the unit and stream a copy to the
computer, both through a FIFO in `/tmp` (so nothing is stored on the unit):

```sh
tools/netdbg/mac/sp16ssh 'cat /proc/mtd'          # 16 partitions on 1.60: mtd0 boot ... mtd15 block_all

# MD5 on the unit (nanddump --bb=padbad: ECC-corrected data, no OOB, bad blocks filled with 0xFF)
tools/netdbg/mac/sp16ssh 'rm -f /tmp/nd.fifo; mkfifo /tmp/nd.fifo; nanddump --bb=padbad -f /tmp/nd.fifo /dev/mtd3 2>/dev/null & md5sum < /tmp/nd.fifo; rm -f /tmp/nd.fifo'

# the same bytes streamed to the computer
tools/netdbg/mac/sp16ssh 'rm -f /tmp/nd.fifo; mkfifo /tmp/nd.fifo; nanddump --bb=padbad -f /tmp/nd.fifo /dev/mtd3 2>/dev/null & cat /tmp/nd.fifo; rm -f /tmp/nd.fifo' > mtd3_kernel_a.bin
md5 mtd3_kernel_a.bin                              # (md5sum on Linux) must equal the unit's MD5
```

Compare each file's size with `/proc/mtd`.

Also worth saving (all read-only): `/proc/mtd`, `/proc/cmdline`, `fw_printenv` (read only; **never** `fw_setenv`),
`ubinfo -a`, `mtdinfo -a`, `mount`, `dmesg`, and `tar` streams of `/root/pdj`, `/etc` and `/root/data` (for example
`sp16ssh 'tar cf - -C / root/data' > data.tar`). The eMMC holds your samples and can be copied the same way if
you need it (7.3 GB on the measured unit, so slow).

What the backup showed on that unit (no per-unit values):

- All 16 MD5s matched between the unit and the computer. `mtd0`…`mtd12` joined together equal `mtd15` (`block_all`)
  byte for byte.
- One bad erase block (190), inside `kernel_b` past the end of the kernel image. Expected "uncorrectable
  bitflip" messages from `nanddump` at offsets 0x0–0x60000 of `mtd0`: those blocks hold the i.MX6 boot ROM's FCB/DBBT search area,
  which uses a different ECC layout.
- `pdj` (application archive), both kernel banks (identical, `kernel_bank=A`) and the three SquashFS images on the
  `misc` UBI volume are byte-identical to the stock 1.60 package.
- **The bootloader is the factory one**: `U-Boot 2009.08-svn (2016-06-09)`, not the 2019 build inside the 1.60
  package. The 1.60 update did not rewrite the bootloader on this unit.

**Also read `mtd0` raw.** The ECC-corrected image of `mtd0` holds wrong bytes for the boot ROM's control blocks
(the "uncorrectable bitflip" offsets above). The 2026-12-15 backup also kept a raw copy, page data plus OOB with no
ECC (2,112 bytes a page), and that copy is the only faithful record of those blocks. The same FIFO pattern works
with `nanddump --noecc --oob -f /tmp/nd.fifo /dev/mtd0` (flags from mtd-utils 1.5.0 on the unit; the exact flags
used for that backup were not recorded). Then check the whole set on the computer, without the unit:

```sh
python3 -I tools/netdbg/mac/check_backup.py <backup-dir> [--package <dir with the stock 1.60 images>]
```

It compares sizes with `/proc/mtd`, checks that `mtd0`…`mtd12` joined equal `mtd15`, checks the environment's CRC
(without printing any value), decodes the four FCB and DBBT copies from the raw `mtd0`, compares the two U-Boot
copies, summarises the UBI partitions, and with `--package` compares the kernel banks, rootfs and application with
the stock files.

**There is no tested restore.** Nothing has been written back to a unit's NAND. The backup cannot simply be
flashed back: `--bb=padbad` images carry no OOB and shift when written over a different set of bad blocks, the
ECC-corrected `mtd0` is wrong in its first blocks, `data` (`mtd7`) and `misc` (`mtd11`) are UBI and need `ubiformat`
or a rebuild from files rather than `nandwrite`, and `data` was mounted read-write while it was read (on the unit
checked it still extracts cleanly and matches the `tar` of `/root/data`, but the `tar` is the better record). What
can be put back, and how, is in [RESTORE.md](RESTORE.md), every step **untested**. In short: only `boot`, `env` and
`data` hold anything no official package has; everything else comes back with the official 1.60 update.

## Driving a unit hands-off

Since 2026-12-16 an agent with a netdbg shell can **see the screen, read the LEDs and press any control** of a running
1.60 unit with nobody at it, all in RAM. This is how the FX popup lists and the SHIFT step sizes were read
([input-injection.md](../input-injection.md#8-what-it-was-used-for)). Follow these steps in order; each tool says what
it checks before it writes.

**Rules that do not change:**

- **RAM only.** Write only through `/proc/<pid>/mem`, and only with a tool that compares the bytes it replaces first.
  Never write flash, eMMC, `/root/data` or the U-Boot environment (the list in [Safety](#safety)). A power cycle undoes
  every change these tools make.
- **Your presses are real presses.** The injector restores its own bytes, not the settings your presses change. Before
  you press anything, write down how to undo it, and undo it afterwards (turn a value back, close a popup with BACK).
- **Never** use MODE + HOLD or any update or MODE function, never save, load, delete or overwrite projects or samples,
  never press USB STOP (it unmounts the stick that runs netdbg), and never send a panel frame with byte 0 ≥ `0xF0`.
- **Never `strace -f` the application** (it froze the unit once). Read memory instead.
- **Stop if the application restarts or crashes**: check that the pid and the thread count (32 on 1.60) are the same
  at the end as at the start, and report.

**Steps:**

1. **Connect.** Make the stick with [`make_netdbg.py`](../../tools/netdbg/README.md), plug a direct Ethernet cable into
   LINK, hot-plug the stick after the normal screen shows, wait about 10 s, then
   `tools/netdbg/mac/sp16ssh 'cat /proc/version; pidof EP085_Main_R'`. Record the pid and
   `ls /proc/<pid>/task | wc -l`.
2. **Look.** `python3 tools/screen/fbgrab.py -o before.png` ([screen-capture.md](../screen-capture.md)). Wait about
   0.6 s after any action before grabbing; grab again if a picture looks half drawn.
3. **Read the LEDs.** The output frame is what the application sends to the panel 66 times a second
   ([control-panel/output-frame.md](../control-panel/output-frame.md)); `Injector.leds()` decodes it, or use
   [`out_capture.sh`](../../tools/netdbg/mac/out_capture.sh) for a recording. Save the starting frame: at the end it
   should be byte-identical.
4. **Inject.** With [`tools/inject/`](../../tools/inject/README.md), either from Python:

   ```python
   from inject import Injector
   with Injector() as sp:            # guarded install; reverted on exit, Ctrl-C, or if the link drops
       sp.touch(600, 60)             # tap a screen pixel (800x480)
       sp.press("HOME"); sp.hold("SHIFT"); sp.encoder(3, +1); sp.release("SHIFT")
       sp.grab("after.png"); print(sp.leds()["on"])
   ```

   or as one logged sequence: `python3 tools/inject/do.py tap:600,60 wait:0.6 grab:mixer press:HOME wait:0.5 grab:home`.
   Find screen coordinates on a grab; button names are in
   [input-map.tsv](../control-panel/data/input-map.tsv) (test-mode labels and panel names both work).
5. **Revert and verify.** Leaving the `with` block reverts. Then check, read-only:
   `python3 tools/inject/inject.py state` must print `clean orig orig zero` (hook, trampoline and data back to the
   original bytes); the pid and thread count must equal step 1; the LED frame should be byte-identical to the start,
   and a final grab should look the same. After a page has been redrawn, a few dozen anti-aliased text pixels can differ
   by one colour step from the first grab (seen on 2026-12-16), so compare the screen by eye or allow that, not byte
   for byte.
6. **Report** what changed and what you restored. If anything is not back as it was, say so; the owner can power-cycle
   the unit, which restores everything these tools touched.
