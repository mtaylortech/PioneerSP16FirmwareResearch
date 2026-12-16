# Revert and recovery: what is known before a unit is touched

Scope: firmware **1.60**, the conservative package layout in [FORMAT.md](FORMAT.md),
and the USB update path. Almost everything here is **static analysis** of the
shipped firmware (updater study, `U-F…`). Nothing has been tried on a physical
unit. Read it as a map of where the risks are, not as a promise of recovery.
See [DISCLAIMER.md](../../DISCLAIMER.md).

**Every recovery step on this page is untested on hardware.** The 2026-12-16 additions (power loss
by stage, `need_update_again`, a lost environment, the factory U-Boot's commands, the boot-ROM
route) come from the 1.60 initramfs `init`, the package's `pre_update.sh`, `/root/pdj/apl_start`, the
`update` program's strings, the factory U-Boot copy in one unit's flash backup, and user-mode
emulation of the firmware's `fw_printenv` (findings `R-F01`–`R-F23` in the
[recovery findings ledger](../../research-notes/R-recovery/findings-ledger.md); one branch patched to force its NAND code path,
because the emulator cannot read the boot-mode register it uses to choose that path). Writing a flash backup back to a unit is on its own page,
[RESTORE.md](RESTORE.md).

## The short version

| Question | Answer | Basis |
|---|---|---|
| Where does the USB updater run from? | The **initramfs built into the kernel image** (`uImage`), before the root filesystem is switched to. It is not in `pdj.tar.gz`. The `pdj/versionup/check_sig` copy is byte-identical but nothing calls it. | U-F12, U-F15, U-F16 (static) |
| Does a custom package remove the updater? | Not in the conservative layout. It writes the **stock** kernel to the inactive bank and switches to it, so the updater code that next boots is stock. | U-F10, U-F35, HF-F16 (static) |
| What is the intended way back? | Run the normal USB update with a known-good package: the official 1.60 `.UPD`, or the reference no-op build ([below](#which-package-to-revert-with)). | Vendor procedure + U-F12 |
| Does a broken app stop the updater? | Statically no: the update gate in `/init` comes before the application starts and does not depend on it. That this works at runtime on a unit whose application is broken is **likely**, not shown. | U-F12 (code path confirmed; runtime `likely`), U-F46 |
| Is there automatic fallback if a kernel fails to boot? | **No.** U-Boot runs one boot command, with no boot counter and no automatic switch to the other bank or to SD. On one 1.60 unit the live environment agrees (`bootcmd=run bootcmd_nand`, bank from `kernel_bank`, `bootdelay=0`), and both banks held the identical official 1.60 kernel ([system-survey.md](../system-survey.md#boot-u-boot-environment-and-kernel-banks)) | U-F9 (static); physical read 2026-12-16 |
| Is the root filesystem redundant? | **No.** One rootfs region (mtd5); the conservative layout never writes it. | U-F11 |
| Is the bootloader touched? | Not by the conservative layout (no `u-boot.bin.nand`). An **official** package does carry it, and an "ALL" type update erases all of mtd0 first. | U-F20, U-F33 |
| Can user data be erased? | Yes, if the environment says the data partition is not formatted or its mount fails. Back up first. | U-F32, U-F63 |
| Does a stuck `need_update_again=true` need a serial console? | **Probably not.** The stock `pre_update.sh` runs `fw_setenv need_update_again false` before `update` reads the flag whenever the live `partition` equals the package's, so the official 1.60 update should clear it; a different `partition` costs one extra run ([below](#a-stuck-need_update_again)). | Static (`pre_update.sh` L10–14, U-F26, U-F47); untested |
| What if power is cut during an update? | Depends on the stage. Everything except the U-Boot stage of an "ALL" update and an environment write should leave the USB updater reachable ([table](#power-loss-during-an-update-stage-by-stage)). | Static; untested |
| What if the U-Boot environment is corrupted? | U-Boot still boots, but Linux cannot read or rewrite the environment: the firmware's `fw_printenv` and `fw_setenv` fail on a bad CRC. Boot stops at a failed network root. The USB updater probably still starts with the gesture, but it **cannot repair the environment**. Needs a U-Boot prompt ([details](#a-lost-environment)). | Static + patched user-mode emulation of `fw_printenv`; untested |
| Can a flash backup be written back? | Only part of it should be, and never as whole-partition images. See [RESTORE.md](RESTORE.md). | Untested |

## How the official update starts (vendor procedure)

From AlphaTheta's *TORAIZ SP-16 Firmware Update Guide*
(<https://support.alphatheta.com/en-US/articles/4414382699929>, checked
2026-12-12):

1. Use a USB mass-storage stick formatted **FAT or FAT32**, with the file named
   exactly **`TORAIZSP16.UPD`** in the **root directory**.
2. Unit powered off, with nothing connected (no USB memory, LINK or computer).
3. Hold **[MODE] + [HOLD]** while switching the power on. When *"Connect USB
   storage device into top USB slot"* appears, release both buttons.
4. Insert the stick. A progress bar appears; do not switch off. The vendor
   gives about 2 minutes for an official update, ending with *"Firmware update
   is complete. Turn the power off/on before using"*.
5. *"MAIN update file is corrupt"*: the file was rejected. Re-download or try
   another stick. If the progress bar has not moved after 10 minutes, or
   *"MAIN firmware update failed"* appears, the vendor says to contact support.

The research matches this statically. The script looks for `TORAIZSP16.UPD`
(or `apl*h.bin`) at the root of a vfat stick (U-F17). The panel controller
reports the update keys, which set `usb_versionup` (U-F17, U-F46). Matching
the MODE+HOLD gesture to the specific panel-MCU byte pattern has **not** been
traced. A custom package is a different file from the one the vendor's timing
and messages describe. Only the file name and the path are the same.

## What happens on each kind of failure

From the initramfs `/init` and the `update` program, static unless marked.

| Failure | What the unit does | Way back (status) | Basis |
|---|---|---|---|
| Marker or CRC wrong | "File is corrupt" screen; no install; boot continues normally | Nothing to recover | U-F15 |
| Decrypt or ISO mount fails | `update` never runs; boot continues | Nothing to recover | U-F18, U-F49 |
| `update` fails part-way (write/verify error) | Prints "UPDATE NOT successfully finished" and **hangs until power-cycled**. No bank switch; the old kernel stays selected. A partly written partition can remain. | Power-cycle, then run the update again with a known-good package (`likely`) | U-F10, U-F23, U-F49 |
| Power lost during writing | Depends on what was being written: see [the stage table](#power-loss-during-an-update-stage-by-stage) | Usually the USB update again; not for U-Boot or the environment | Static (initramfs `init`, U-F21); untested |
| Installed, but `pdj/apl_start` missing or not executable | Boot completes; the application is silently not started ("soft brick") | USB update again (`likely`) | U-F81, U-F84 |
| Installed, but the archive is over a boot limit | Files silently missing after extraction (for example no `apl_start`), as above | USB update again (`likely`); the builder refuses such archives | U-F78, U-F79, U-F82 |
| A startup hook runs in the foreground or never returns | Application launch is delayed or blocked | USB update again (`likely`) | U-F98, HF H11 control |
| A package's `pre_update.sh` sets `need_update_again=true` | That update shows "Need Update again" and **sleeps with no writes** | Run the official 1.60 update; its `pre_update.sh` clears the flag first (`likely`; [details](#a-stuck-need_update_again)) | U-F26, U-F48; `pre_update.sh` L10–14 |
| U-Boot environment corrupted (bad CRC) | U-Boot boots bank A from its built-in default. Linux's `fw_printenv` fails, so the initramfs falls back to a network root and the boot fails there; every `fw_setenv` fails too | U-Boot prompt only ([deeper routes](#deeper-recovery-routes)); `setenv` the variables from your backup's `fw_printenv`, then `saveenv` | U-F10; [lost environment](#a-lost-environment) |
| `usb_versionup` left `on` or `all` in the environment | The initramfs starts the updater at **every** boot and waits on the *"Connect USB storage device"* screen until a stick with an update file is inserted | Insert a stick with the official file; a successful run sets it `off` (`init` L136). **Use `on`, never `all`:** `all` makes the official package an ALL update, which erases `mtd0` and replaces the factory U-Boot (U-F28, U-F20) | Static: `subucom_read` copies the environment value into `/usb_versionup` |
| Panel MCU programming interrupted | That MCU's update flag can be left so it stays in its boot code at reset (U-F40). If it is PANELCOM2, the MODE+HOLD gesture may no longer reach the updater (L) | Set `usb_versionup=on` (not `all`) in the environment (from netdbg or a U-Boot prompt) so the updater starts without the gesture; the official package reprograms both MCUs (`likely`) | U-F34, U-F40, U-F12 |
| Kernel written correctly but does not boot | No automatic fallback | From a U-Boot prompt, boot the other bank or a kernel loaded over serial, Ethernet or the eMMC ([deeper routes](#deeper-recovery-routes)); unproven | U-F9 |
| Bootloader (`mtd0`) damaged | Not reachable by the conservative layout; an official ALL update rewrites `mtd0`. With no valid boot block the i.MX6 boot ROM cannot load U-Boot | Boot ROM serial download only (unproven); see [RESTORE.md](RESTORE.md#boot-partition-mtd0) | U-F20 |

Two rules follow from the table:

- **Never ship a modified `pre_update.sh`, `fw_env.txt` or `release.txt`.** The
  package's own `pre_update.sh` runs as root before any check, and it can
  leave the unit refusing all later updates (U-F45–U-F48). The builder copies
  all three unchanged.
- **Never omit the kernel image.** After a successful update, the bank is
  switched whether or not a kernel was written (U-F35).

## Power loss during an update, stage by stage

The 1.60 `update` writes in this order: U-Boot (ALL updates only) → kernel to the inactive bank →
`rootfs1`…`4` → application → `misc` → `data` (only when the environment asks), with the two panel
MCUs programmed in parallel threads (U-F21, U-F22). It sets `update_status=failure` and
`boot_type=update` first, but nothing reads them at boot (U-F23). It flips `kernel_bank` only after
everything succeeded (U-F10). What a power cut at each stage leaves, statically:

| Cut during | Next power-on | Way back (untested) |
|---|---|---|
| `pre_update.sh` or an environment write (`fw_setenv`, several per update) | If the cut lands inside the erase-and-rewrite of the single environment block: a corrupted environment | [A lost environment](#a-lost-environment) |
| U-Boot (`mtd0`, ALL updates only) | `mtd0` is erased whole before `kobs-ng` writes it (U-F20): no boot block, nothing starts | Boot ROM serial download only |
| Kernel (inactive bank) | The old bank is still selected: the unit boots the previous firmware normally | Run the update again |
| `rootfs` (`mtd5`) | The kernel boots; its initramfs unpacks broken archives (errors are ignored) and **then** checks for an update before `switch_root` (`init` L339–353). Without the gesture, the boot fails after `switch_root` | Hold MODE+HOLD at power-on and run the official update (`likely`, U-F12) |
| Application (`mtd6`) | As above; without an update the application silently does not start (U-F81) | Official update (`likely`) |
| `misc` (`mtd11`, UBI) | The update check comes before `misc` is mounted (`init` L347 vs L475), so the updater is still reachable; the system without its `/usr` images is not usable | Official update (`likely`) |
| `data` (`mtd7`) | Settings and pad calibration lost or unreadable; the unit should still boot | Official update, then [restore the settings](RESTORE.md#settings-mtd7) |
| Final environment step (`finEnv`: bank flip, `partition`, `loadaddr`) | All images are complete; a cut inside its environment writes corrupts the environment | [A lost environment](#a-lost-environment) |
| Panel MCU (parallel) | See the failure table above | `usb_versionup=on`, then the official update |
| First boot after a layout change or a settings restore | `apl_start` erases and rebuilds `data` (`mtd7`) from `data_raw` before the application starts; a cut leaves `ubifs_data_update=true`, and the next boot tries again | Let it finish; settings may be lost, not the ability to boot (L) |
| First boot with `ubifs_formatted=false` (SD-path installs) | The initramfs erases and reformats `misc` from a raw copy (`init` L392–473); a failure shows "NeedToUpdate" | The update gate (L347) comes first, so the official update is reachable (`likely`) |

## A stuck `need_update_again`

`update` reads `need_update_again` right after it sources the package's `pre_update.sh`, and sleeps
with no writes when the value is `true` (U-F26, U-F36, U-F47). The stock 1.60 `pre_update.sh`:

- compares the live `partition` variable with the one in the package's `images/fw_env.txt`;
- if they are equal, runs `fw_setenv need_update_again false` (L13–14), so the same update carries on;
- if they differ, treats it as a layout change: tars `/root/data`, writes the tarball to `data_raw`
  (`mtd9`), sets `need_update_again=true`, `ubifs_data_update=true` and the package's `partition`
  (L17–80). That run shows "Need Update again" and stops. The next run finds the layouts equal and
  goes ahead, and the next boot's `apl_start` rebuilds the settings partition from the tarball.

So a flag left `true` by a custom package should be cleared by **one** run of the official 1.60
update, or two if the custom package also changed `partition`. This is the vendor's own two-pass
design, read statically; it has not been tried on a unit. A package whose `pre_update.sh` keeps
setting the flag cannot clear itself, which is why custom packages ship the stock script unchanged.

## A lost environment

The environment is one 128 KiB copy at `mtd2` offset 0 with a CRC (HW). If the CRC is bad:

- **U-Boot** uses its built-in default (U-F10). The checked unit's factory U-Boot (read from its
  flash backup) has a default that boots NAND bank **A** with `bootdelay=0`, `rootfs=nand` and the
  full 1.60 partition map, but a Freescale placeholder MAC.
- **Linux cannot read or write it.** The vendor's `fw_printenv` (both the initramfs copy and the one
  in the root filesystem) carries a changed read loop: on a CRC mismatch it moves on to the next
  erase block of the range and finally fails with "Too few good blocks within range", rather than
  falling back to a default environment. In user-mode emulation with its NAND path forced, a
  corrupted block made `fw_printenv -n rootfs` fail at once (exit 1), the same image with a valid
  CRC printed `nand`, and `fw_setenv` exited 1 without changing the image. (An unpatched run against
  a plain file loops forever instead; that is an artifact of the emulation, not the unit.)
- **What the boot then does (static):** the initramfs gets no `rootfs` value, tries three times and
  falls back to `rootfs=nfs` (`init` L195–208). The NFS branch still checks for an update first
  (L534–542), so MODE+HOLD probably still starts the updater; then the NFS mount and `switch_root`
  fail. Netdbg is not reachable, because userspace never starts.
- **The updater cannot repair it.** Every `fw_setenv` fails, and with an empty `partition` the stock
  `pre_update.sh` takes its layout-change branch (erasing and rewriting `data_raw`); the run writes
  images but cannot flip `kernel_bank` or reset anything. Do not run updates in this state.

What is left is a U-Boot prompt: `setenv` each variable from your backup's `fw_printenv` (U-Boot's
`saveenv` writes a fresh block with a valid CRC), or load a saved valid environment block into RAM
and `nand write` it to `mtd2` offset 0. Both need the serial console below. From a **running**
Linux, before damage, the only repair for a block that has gone bad is `flash_erase /dev/mtd2 0 1`
plus `nandwrite -p` of a saved valid block, which is why [RESTORE.md](RESTORE.md#environment-mtd2)
asks for a copy of that block on the unit before any environment write. With no redundant copy,
the environment is the most fragile part of the flash after `mtd0`.

## Which package to revert with

| Revert package | For | Against |
|---|---|---|
| Official 1.60 `.UPD` (pinned `ff1cc60c…`) | The vendor's own tested path; restores every component, including the root filesystem and panel firmware | A full update. If the panel selects an "ALL" update it erases and rewrites the bootloader (U-F20, U-F28), as any official update does. It also programs both panel MCUs (U-F34). |
| Reference no-op build (`0f5838eb…`, [tools/upd/README.md](../../tools/upd/README.md)) | Same conservative writes as the custom package: stock kernel to the inactive bank, stock application. No bootloader or panel flash writes. | Itself a custom-built package, accepted only in emulation (HF-F13 Gate A; Gates B/C for equivalent candidates). Never installed on a unit. |

Suggested order for a first hardware session: confirm the official 1.60 update
works on the unit **before** installing anything custom. Then you know the
update gesture, the stick and the vendor path work on that unit. See
[HARDWARE-TESTING.md](HARDWARE-TESTING.md).

## Deeper recovery routes

If the USB updater itself can no longer start (broken bootloader, a kernel that does not boot, a lost
environment), only lower-level routes are left. **None has been demonstrated on an SP-16**, and the
physical questions (where the UART and JTAG pads are, their voltage) are all open.

### Serial console and a U-Boot prompt

| Fact | Basis |
|---|---|
| Console on `ttymxc0` at 115200 (`console=ttymxc0,115200` on the kernel command line) | HW ([system-survey.md](../system-survey.md)) |
| `bootdelay=0` | HW |
| In the **2019** U-Boot shipped in the 1.60 package, the autoboot abort check is still live with `bootdelay=0`; a continuous stream of characters from power-on is the credible way to stop autoboot | Static, U-F13 |
| The unit actually runs its **factory** U-Boot 2009.08-svn (2016-06-09), a different build. It contains the "Hit any key to stop autoboot" prompt, but whether its abort check runs at `bootdelay=0` has **not** been analysed | Offline (flash backup) |
| `jtag=on` is passed to the kernel; what it switches on is not known | HW / L |

Commands present in the factory U-Boot (offline, from its command table and help strings), and what
each would be good for. All untested:

| Need | Command (factory U-Boot) | Notes |
|---|---|---|
| Boot the other bank once | `setenv kernel_bank B; run bootcmd` | Not saved unless you `saveenv` |
| Fix the environment | `printenv`, `setenv …`, `saveenv` | Take the values from your backup's `fw_printenv`, not another unit's |
| A kernel over serial | `loady ${loadaddr}` (also `loadb`, `loads`) | A 4.7 MB `uImage` at 115200 baud takes about 7 minutes |
| A kernel over Ethernet | `tftpboot ${loadaddr} uImage` (also `dhcp`, `bootp`, `nfs`, `ping`) | The environment already has `serverip`/`ipaddr` on 192.168.1.x. The kernel's own network works on the LINK port (netdbg), but whether U-Boot's does (PHY reset, wiring) is unknown |
| A kernel from the internal eMMC | `mmc rescan`, `fatls mmc <dev>:1`, `fatload mmc <dev>:1 ${loadaddr} uImage` | The eMMC's partition 1 is the FAT32 volume the unit exposes in USB storage mode (HW), so a file can be put there from a computer. Which `<dev>` U-Boot gives the eMMC is unknown (the environment's unused `bootcmd_mmc` says 1) |
| Then boot it | `run bootargs_base bootargs_nand; bootm ${loadaddr}` | |
| Rewrite a kernel bank | `nand erase 0xF00000 0xA00000; nand write ${loadaddr} 0xF00000 ${filesize}` (bank B) | U-Boot's `nand write` in this generation skips bad blocks, as the boot's `nand read` does (L). Write the inactive bank |
| Enter the boot ROM's serial download mode | `download_mode` | Present in the factory build too ("enter i.MX serial/usb download mode"). In the 2019 build it sets two SRC registers and resets (U-F8) |

**Never** use `nand scrub` (erases factory bad-block marks), `nand markbad`, `nand biterr`, or
`imxotp` (programs the SoC's one-time fuses, permanently).

The factory U-Boot has no `ubi` and no `usb` commands, so the UBI partitions and a USB stick are out
of reach from its prompt.

### i.MX6 boot ROM serial download

When the i.MX6 boot ROM finds no valid boot image (for example after `mtd0` was erased) it falls
back to serial download, and `download_mode` asks for it on purpose (general i.MX6 behaviour; not
seen on an SP-16). It listens on UART and on the SoC's USB OTG port. **The unit's computer-facing
USB socket is probably not that port:** the kernel log shows the USB MIDI gadget running on an
external Epson S1R72V27 device controller ("g_midi gadget: using s1r72v27"), while both of the
SoC's own USB controllers come up as hosts (HW, boot log of the backup). Where the SoC's OTG lines
go on the board (a host socket, the internal hub, or nowhere) is unknown. If they are reachable, a
host tool such as NXP's `uuu` or `imx_usb_loader` could load a U-Boot into RAM. The factory U-Boot image in `mtd0` is an
i.MX "plugin" image (IVT at `0x400`), the format those loaders expect for NAND-boot images; whether
they load this one is untested. **The SoC is not fused for secure boot.** On one 1.60 unit (2026-12-16, a read-only `cat` of the
kernel's OTP files), `HW_OCOTP_CFG5` = `0x0` and `HW_OCOTP_CFG4` = `0x0`; `HW_OCOTP_SCS` does not
exist on this kernel. Read with the i.MX6 fuse map, `SEC_CONFIG` is not blown, so HAB is open and
the boot ROM would accept an unsigned image. `BT_FUSE_SEL` is 0, so the boot device comes from the
boot-mode pins, not from fuses. `SJC_DISABLE` and `JTAG_SMODE` are 0, so the fuses do not disable
JTAG either (HW for the values, L for the decoding). **Never write to `/sys/fsl_otp`: a write
programs a fuse, permanently.**

### SD card and JTAG

No external card slot is known on the SP-16; `mmcblk0` is the internal eMMC (HW). There is no
automatic SD fallback (U-F9). JTAG: `jtag=on` is set and the fuses do not disable JTAG (above), but no connector or probe
session is known.

### Factory test mode

The service manual documents HOLD + TRACK + step 1 at power-on ([hardware.md](../hardware.md)). Not
verified on any unit; no code loader is documented.

Contributions that settle any of these on real hardware are the most valuable thing missing
([HARDWARE-TESTING.md](HARDWARE-TESTING.md#what-would-help-most)). Record them as physical findings
for the exact unit, firmware and package.

## Before a first physical test

- [ ] Projects and samples backed up off the unit (USB storage mode,
      [storage.md](../storage.md)).
- [ ] The unit runs **1.60**: UTILITY → *Version No.* Update with the official
      file first if not. Every pin and address here is 1.60-only.
- [ ] Official 1.60 update performed once on this unit, successfully.
- [ ] Candidate built from pinned inputs; `iso_diff.py` PASS; Gate A ACCEPT;
      Gates B and C passed for this exact SHA-256, or you accept that they did
      not run ([VALIDATION.md](VALIDATION.md)).
- [ ] The stick holds exactly one file, `TORAIZSP16.UPD`, whose hash you have
      checked against the tested candidate.
- [ ] A revert package on a second stick, also hash-checked.
- [ ] A read-only flash backup of this unit ([NETDBG.md](NETDBG.md#read-only-flash-backup-recipe)),
      checked with [`check_backup.py`](../../tools/netdbg/mac/check_backup.py), and a copy of its
      `fw_printenv` output and `/root/data` tar kept off the unit.
- [ ] You accept that a unit-specific failure may not be recoverable.
