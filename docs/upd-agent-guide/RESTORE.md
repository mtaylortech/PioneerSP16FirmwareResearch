# Restoring NAND from the read-only backup (untested)

> **Untested on hardware.** Nothing on this page has been run on a unit. Every recipe here is
> derived from the shipped 1.60 firmware's own scripts and tools, from an offline check of one
> unit's backup, and from general NAND and UBI behaviour. A wrong step can leave the unit
> unbootable, and some of the ways back need a serial console or the i.MX6 boot ROM, which nobody
> has reached on an SP-16 yet ([RECOVERY.md](RECOVERY.md#deeper-recovery-routes)). Read
> [DISCLAIMER.md](../../DISCLAIMER.md) first.

Scope: firmware **1.60**, the 256 MiB Macronix NAND and the 16-partition map in
[system-survey.md](../system-survey.md#storage-nand-and-emmc), and a backup made with the
[read-only recipe in NETDBG.md](NETDBG.md#read-only-flash-backup-recipe). Tags: **static** means read
from the shipped firmware; **offline** means checked against one unit's backup files on a computer;
**HW** means seen on a unit; **L** means inferred. The numbered findings with their evidence are
`R-F01`–`R-F23` in the [recovery findings ledger](../../research-notes/R-recovery/findings-ledger.md).

## The short version

- **Most of the backup is the stock 1.60 package.** On the one unit checked, the kernel banks, the
  four rootfs archives and the application archive are byte-identical to the official 1.60 `.UPD`
  (offline), and the three SquashFS images on `misc` have the stock MD5s (HW, hashed on the unit).
  To put those back, **run the official 1.60 USB update**, not a raw write. That is the vendor's own
  path. It reads back and MD5-checks the kernel, rootfs and application images; the UBI volumes
  (`misc`, `data`) and U-Boot get no content check (U-F2, U-F20, U-F21)
  ([RECOVERY.md](RECOVERY.md#how-the-official-update-starts-vendor-procedure)).
- **Three partitions hold things no package has:** `boot` (`mtd0`, the factory U-Boot and the boot
  ROM's control blocks), `env` (`mtd2`, the U-Boot environment with the unit's own MAC address) and
  `data` (`mtd7`, settings and pad calibration). Those are what the backup is for.
- **Never write a whole-partition image from the backup with `nandwrite`.** The images were read
  with `--bb=padbad` (ECC-corrected, no OOB, bad blocks filled with `0xFF`), and `nandwrite` skips
  bad blocks on the way in, so any bad block in the target range shifts everything after it by one
  erase block. Write the **payload** (the `uImage`, the archive, the tarball) at the offset the
  firmware reads it from, exactly as the vendor updater does.
- **Never `nandwrite` `mtd0`**, and never write `mtd13`–`mtd15` (they overlap the others).

## What the backup is good for, partition by partition

| mtd | Name | Content on the checked unit | Unique to the unit? | How to put it back (untested) |
|---|---|---|---|---|
| 0 | `boot` | Boot-ROM control blocks (FCB, DBBT) in blocks 0–7; two identical copies of **factory U-Boot 2009.08-svn (2016-06-09)** at `0x100000` and `0x200000` | **Yes.** No official package we have carries this U-Boot build: the `u-boot.bin.nand` in each of the 1.20, 1.30, 1.31, 1.40 and 1.60 packages (and two undated images) differs from it (offline, compared byte for byte on the research computer; those packages are not in this repository) | Leave it alone unless it is damaged. See [Boot partition](#boot-partition-mtd0) |
| 1 | `reserve1` | All `0xFF` | No | Nothing to restore |
| 2 | `env` | One environment copy in block 0, CRC valid; blocks 1–7 erased | **Yes**: the unit's MAC address lives only here (the factory U-Boot's built-in default has a Freescale placeholder MAC) (offline) | [Environment](#environment-mtd2) |
| 3, 4 | `kernel_a`, `kernel_b` | The stock 1.60 `uImage` (4,732,596 B) then `0xFF`; one bad block (190) in `kernel_b` at `0x8C0000`, past the kernel | No | Official update; or [kernel bank](#kernel-banks-mtd3-mtd4) |
| 5 | `rootfs` | The four stock `rootfs1…4.tar.gz` at `0`, `0x800000`, `0x1000000`, `0x1800000`, each followed by `0xFF` | No | Official update; or [archive partitions](#rootfs-and-application-mtd5-mtd6) |
| 6 | `pdj` | The stock `pdj.tar.gz` (4,561,658 B) then `0xFF` | No | Official update; or [archive partitions](#rootfs-and-application-mtd5-mtd6) |
| 7 | `data` | UBI, one dynamic volume `data` holding `Toraiz_SP16.dat`, `padcalibration.xml` and `threepadcalibration.xml` | **Yes** | [Settings](#settings-mtd7) |
| 8, 9, 10 | `reserve2`, `data_raw`, `reserve3` | All `0xFF` | No | Nothing to restore (`data_raw` is the vendor's scratch area for settings, below) |
| 11 | `misc` | UBI, one volume `misc` with the stock `bin.sfs`, `lib.sfs`, `share.sfs` | No | **Official update only** (it is in use while the unit runs) |
| 12 | `reserve4` | All `0xFF`: the application's crash handler has never formatted it on this unit | No | Nothing to restore; erasing it puts it back as found |
| 13–15 | `block_boot`, `block_linux`, `block_all` | Aliases of 0–4, 5–12 and the whole chip | — | **Never write** |

The "content" column is from one unit (offline, 2026-12-16). Check your own backup before relying on
it: [`check_backup.py`](../../tools/netdbg/mac/check_backup.py) repeats these checks on any backup
folder without touching a unit.

## Rules that apply to every recipe

1. **Have a way back before you write.** For anything but `mtd0` that means: the official 1.60
   `.UPD` on a FAT32 stick, and the update gesture shown to work on this unit
   ([RECOVERY.md](RECOVERY.md#before-a-first-physical-test)). For `mtd0` it means a serial console
   or a boot-ROM route you have actually reached, which nobody has yet.
2. **Write the inactive copy first, verify it, then switch.** That is how the vendor updater handles
   the kernel (`kernel_bank`). Where there is only one copy (`mtd0`'s firmware copies aside, every
   other partition), a power cut in the middle leaves that partition broken; see
   [RECOVERY.md](RECOVERY.md#what-happens-on-each-kind-of-failure) for what each one does to the
   next boot.
3. **Erase with `flash_erase`, write with `nandwrite -p`, read back with
   `nanddump --bb=skipbad --omitoob -l <length>` and compare checksums.** This is the vendor
   updater's own sequence (`erase`, `nandwrite -p -s <offset>`, `nanddump -q --omitoob --bb=skipbad
   -s …`, md5 compare; static, U-F2, U-F19). `flash_erase` and `nandwrite` skip bad blocks, and the
   firmware's readers (`nanddump --bb=skipbad` in the initramfs, `nand read` in U-Boot) skip them the
   same way, so writer and reader agree.
4. **Keep the unit on mains power and do not touch it** during a write. Do not run anything that
   opens `/dev/watchdog` (the kernel has `WATCHDOG_NOWAYOUT=y`; a reset in the middle of a write is
   a power cut).
5. **Do one partition per session** and read the result back before the next.

The tools are on the unit: the stock `bin.sfs` (mounted on `/usr/bin` from `misc` at boot) holds
mtd-utils 1.5.0 (`flash_erase`, `nandwrite`, `nanddump`, `ubiformat`, `ubiattach`, `ubidetach`,
`ubimkvol`, `ubiupdatevol`, `mtdinfo`), `kobs-ng` (byte-identical to the initramfs copy that the
updater uses), `fw_printenv`/`fw_setenv` and the vendor's `format_ubifs` (static, listed from the
1.60 `bin.sfs`). A netdbg root shell
([NETDBG.md](NETDBG.md)) reaches them. netdbg itself depends on the root filesystem's udev rule and
on `decrypt_autoexec.sh` in the application archive, so it is not available when `mtd5` or `mtd6`
is broken.

## Kernel banks (mtd3, mtd4)

U-Boot reads 5 MiB from the start of the bank named by `kernel_bank`
(`nand read ${loadaddr} 0x500000 0x500000` for A, `0xF00000` for B) and has no fallback (static,
U-F9; HW, [system-survey.md](../system-survey.md#boot-u-boot-environment-and-kernel-banks)). Both
banks hold the same stock kernel on the checked unit, so there is normally nothing to restore.

To rewrite the **inactive** bank from a netdbg shell (here B, when `fw_printenv -n kernel_bank`
prints `A`), using the stock `uImage` (the backup's bank equals it byte for byte):

```sh
# on the unit, with uImage copied to /tmp (4.7 MB; /tmp is a 10 MB tmpfs, so do not
# write a second copy there: checksum the read-back through a pipe)
md5sum /tmp/uImage
flash_erase /dev/mtd4 0 0
nandwrite -p /dev/mtd4 /tmp/uImage
nanddump -q --omitoob --bb=skipbad -l 4732596 /dev/mtd4 | md5sum
```

Only when the two MD5s match, and only if you need the unit to boot that bank, switch with
`fw_setenv kernel_bank B` (an environment write: save the environment block first, see
[Environment](#environment-mtd2)). If `nanddump` cannot stream to a pipe on your unit
(see [NETDBG.md](NETDBG.md#safety) on `-f -`), use a FIFO as the backup recipe does. Never
rewrite the bank that `kernel_bank` names: if that write fails, the unit has no kernel to boot.

Do **not** write `mtd4_kernel_b.bin` from the backup: it is 10 MiB with the bad block's 128 KiB
filled with `0xFF`, and on a unit whose bad blocks are elsewhere that filler lands on good flash
while the real data after it shifts.

## Rootfs and application (mtd5, mtd6)

Both are raw gzip archives, not filesystems. The initramfs reads them at fixed offsets and fixed
lengths at every boot (`nanddump -q --omitoob --bb=skipbad --length=<stock size> -s <offset>`;
static, U-F76, U-F78) and unpacks them into RAM, so the running system never mounts them and they
can be rewritten while it runs. The vendor updater erases all of `mtd5` once and then writes the
four archives at `0`, `0x800000`, `0x1000000` and `0x1800000` (static, U-F19).

Prefer the official update. If you must do it by hand, use the **stock package files** (identical to
what the backup holds) rather than cutting them out of the padded images:

```sh
flash_erase /dev/mtd5 0 0
nandwrite -p -s 0x0000000 /dev/mtd5 /tmp/rootfs1.tar.gz   # repeat for 2, 3, 4 at their offsets
```

`/tmp` holds 10 MB, so copy and write one archive at a time. Verify each with `nanddump` at the
same offset and the archive's own length. The archives' sizes must stay **exactly** the stock ones:
the initramfs constants are built into the kernel, and a different size is silently cut or padded
(U-F78). `mtd6` is the same with `pdj.tar.gz` at offset 0.

A power cut in the middle leaves the next boot without a working root filesystem or application.
The USB updater still runs in that state, because it lives in the kernel's initramfs and the update
check comes before `switch_root` (static, `init` L347–353; runtime `likely`, U-F12).

## Settings (mtd7)

`mtd7` is UBI with one UBIFS volume mounted read-write on `/root/data` while the application runs.
Two facts shape the restore:

- **The dump was taken from a mounted, live filesystem.** On the checked unit it is still readable
  offline (`ubireader` extracts the volume with no errors), and the three files it holds are
  byte-identical to the `tar` of `/root/data` taken a few minutes later (offline). That is one
  unit at one quiet moment; another dump can catch the application mid-write. **Use the `tar` of
  `/root/data` as the record of the settings**, and the `mtd7` image only as a cross-check.
- **A raw write-back would destroy UBI's erase counters.** UBI keeps a per-block erase counter and a
  volume table in each block's headers; `nandwrite` of the dump would copy this unit's old counters
  onto whatever blocks it lands on. UBI partitions are written with `ubiformat` (which keeps the
  target's own counters) or rebuilt from files.

The firmware already has a way to rebuild `data` from a tarball, used when an update changes the
partition layout (static):

1. The package's `pre_update.sh` tars `/root/data` (relative paths, `tar czf /data.tar.gz *` run in
   the mounted volume), erases `data_raw` (`mtd9`, through `mtd15` at its offset) and writes the
   tarball there with `nandwrite -p`, then sets `ubifs_data_update=true`.
2. On the next boot, `/root/pdj/apl_start` sees `ubifs_data_update=true`, reads **the first
   128 KiB** of `mtd9` (`nanddump --length=0x20000`), runs
   `format_ubifs data /dev/mtd7 <tarball>` (erase, `ubiformat`, `ubiattach`, `ubimkvol`, mount,
   `tar zxf` into `/root/data`) and, if that succeeds, sets `ubifs_data_update=false`. This runs
   before the application starts.

That gives the least invasive restore (untested), from a netdbg shell, with the application left
running and nothing UBI-related touched by hand:

```sh
# on the computer: rebuild a tarball with relative paths from the backup's tar of /root/data.
# On a Mac, keep bsdtar from adding ._* files and your own user id:
mkdir d && tar xf live_root_data.tar -C d
(cd d/root/data && COPYFILE_DISABLE=1 tar --no-xattrs --uid 0 --gid 0 -czf ../../../data.tar.gz *)
tar tzvf data.tar.gz     # only the settings files, owner root, no ._* entries
gzip -t data.tar.gz && ls -l data.tar.gz   # must be well under 128 KiB (the checked unit's is a few KiB)
# copy it to /tmp on the unit, then on the unit:
flash_erase /dev/mtd9 0 0
nandwrite -p /dev/mtd9 /tmp/data.tar.gz
nanddump -q --omitoob --bb=skipbad -l $(wc -c < /tmp/data.tar.gz) -f /tmp/chk.gz /dev/mtd9
cmp /tmp/data.tar.gz /tmp/chk.gz && fw_setenv ubifs_data_update true
# then power-cycle; apl_start rebuilds mtd7 from the tarball before the app starts
```

The last step is an **environment write**, with the risk described under
[Environment](#environment-mtd2): save the environment block first. Caveats: `apl_start` reads a
fixed 128 KiB, so the tarball is followed by `0xFF` bytes from erased flash and `nandwrite -p`
padding; BusyBox `tar` has been seen to ignore trailing `0xFF` (U-F79), but gzip errors are not
reliably signalled there, so test the tarball before writing it. What `format_ubifs` does is read
from its strings (`flash_erase`, `ubiformat`, `ubimkvol`, `mount -t ubifs`, `tar zxf`, `/root/`),
not traced in code (L). If `format_ubifs` fails, `ubifs_data_update` stays `true` and the
next boot tries again; the settings partition may be left empty, which loses settings, not the
ability to boot. The pad calibration files are in this partition: keep the backup tar.

The direct alternative, `ubiformat /dev/mtd7 -f mtd7_data.bin` from the backup image, needs the
volume unmounted and detached (`umount /root/data; ubidetach -m 7`), which means stopping the
application first, and it fails if the target has fewer good blocks than the image has blocks
(160 on the checked unit, which had none bad). Prefer the tarball route.

## Environment (mtd2)

The environment is a **single copy** at `mtd2` offset 0, 128 KiB with a CRC32, and no redundant
copy (HW). Every `fw_setenv` erases and rewrites that block. If that block ever goes bad, Linux can
neither read nor fix it (the vendor `fw_printenv`/`fw_setenv` fail on a bad CRC), the unit stops
booting at a network-root fallback, and only a U-Boot prompt helps
([RECOVERY.md](RECOVERY.md#a-lost-environment)). So, before **any** environment write:

```sh
# on the unit: keep a copy of the current, valid block in RAM for the whole session
nanddump -q --omitoob --bb=skipbad -l 0x20000 -f /root/env-block0.bin /dev/mtd2
fw_printenv > /root/env-now.txt     # copy both off the unit too; diff env-now.txt against the backup's
```

(`/root` is the RAM root filesystem, larger than the 10 MB `/tmp`.) If a later `fw_printenv`
fails, put that block back at once, while Linux still runs:
`flash_erase /dev/mtd2 0 1 && nandwrite -p /dev/mtd2 /root/env-block0.bin`.

To restore values from the backup, change only the variables that differ, one at a time, and
**single-quote every value**: many contain `;` and `${…}`, and the shell would otherwise cut the
value at `;` or expand `${kernel_bank}` to nothing, which leaves a `bootcmd_nand` that cannot boot
and has no fallback (U-F9).

```sh
fw_setenv usb_versionup 'off'
fw_printenv usb_versionup             # read back and compare with the backup line, character for character
```

Do not touch the boot variables (`bootcmd*`, `bootargs*`, `kernel_bank`, `partition`, `loadaddr`)
unless they differ from the backup. Never copy another unit's environment: it carries that unit's
MAC address (`ethaddr`, and the `fec_mac=` it builds for the kernel).

## Boot partition (mtd0)

`mtd0` is read by the i.MX6 boot ROM, not by Linux, and it is the only partition whose damage cannot
be repaired with the USB updater (the updater lives in the kernel, which U-Boot loads). On the
checked unit (offline, from the raw `mtd_raw/mtd0_boot.noecc_oob.bin`):

| Blocks | Content |
|---|---|
| 0–3 | Four copies of the **FCB** (Firmware Configuration Block), one in the first page of each block. Copies 1–3 are bit-identical; copy 4 differs from them by **two single-bit flips**. The FCB checksum is valid. Decoded: 2048-byte pages, 2112-byte raw pages, 64 pages per block, BCH ECC type 4 with 512-byte chunks, 10 metadata bytes, firmware copy 1 at page 512 (`0x100000`), copy 2 at page 1024 (`0x200000`), 111 pages (`0x6f`) each, DBBT search area at page 256 |
| 4–7 | Four copies of the **DBBT** (discovered bad-block table), each with zero entries |
| 8–9 and 16–17 | The two U-Boot copies, identical. The image is an i.MX "plugin" boot image (IVT at `0x400`) |
| the rest | Erased |

That explains the backup's warnings. The FCB pages are written by `kobs-ng` with the boot ROM's own
ECC layout, which the kernel's BCH settings cannot decode, so `nanddump` reported "3 uncorrectable
bitflip(s)" at `0x0`, `0x20000`, `0x40000` and `0x60000` and the ECC-corrected `mtd/mtd0_boot.bin`
holds **wrong bytes for the FCB pages in blocks 0–3** (the fingerprint appears shifted to offset 6,
among bytes read through the wrong layout). The raw dump holds them as they are on the chip,
including copy 4's two flipped bits, which the boot ROM's stronger FCB ECC is designed to correct.
The DBBT pages (blocks 4–7) and the U-Boot copies are ordinary ECC pages, and the ECC-corrected
dump holds them correctly.

What follows from that:

- **Never `nandwrite` `mtd0_boot.bin` (or any `mtd0` image) back.** Blocks 0–7 would be written
  with the wrong data and the wrong ECC, and the boot ROM would find no valid FCB.
- **The way the vendor writes `mtd0` is `kobs-ng init`.** The 1.60 updater, on an "ALL" update
  only, erases the whole of `mtd0` and then runs `kobs-ng init -v --row_address_size=5` on the package's
  `images/u-boot.bin.nand` (static, U-F20; the command prefix is in `update`'s strings). `kobs-ng` (on the unit, in the root filesystem and in the
  initramfs) builds fresh FCBs from the live NAND geometry, writes a DBBT from the live bad-block
  table, and writes both firmware copies. Its input is a boot image in the same format as the copies
  in `mtd0` (IVT at `0x400`; offline, the 1.60 package's `u-boot.bin.nand` has the same layout).
- **To put the factory U-Boot back** (untested, and only if `mtd0` was damaged while Linux still
  runs, for example by a `kobs-ng` or `flash_erase` that was stopped): cut the first 111 pages of the U-Boot copy at `0x100000` out of the ECC-corrected dump
  (`dd if=mtd0_boot.bin of=uboot-factory.imx bs=2048 skip=512 count=111`), check that the two copies
  agree and that the IVT header (`d1 00 20 40`) sits at offset `0x400`, then run the vendor's
  command with that file in place of the package's. The window in which a power cut bricks the unit starts at the erase and
  ends when `kobs-ng` exits; the vendor's own check is only `kobs-ng`'s exit status (U-F20).
- **Or let the vendor do it:** an official update of type "ALL" rewrites `mtd0` with the 1.60
  package's 2019 U-Boot (static, U-F20, U-F28). That replaces the factory build with a different
  one; the 1.60 research describes the 2019 build, not the factory one.
- A raw write of `mtd0_boot.noecc_oob.bin` (`nandwrite --noecc --oob`) would copy the chip
  bit for bit, flips included. Whether the 3.0 GPMI driver writes raw pages in the same physical
  order it reads them is **not known**, so do not use it.

Once `mtd0` is erased or wrong, the unit does not reach U-Boot, Linux or the USB updater. What is
left is the boot ROM's serial download mode ([RECOVERY.md](RECOVERY.md#deeper-recovery-routes)).

## What this page does not cover

- Restoring the eMMC (samples and projects). It is an ordinary FAT32 volume that the unit exposes in
  USB storage mode ([storage.md](../storage.md)); copy files back the same way.
- The panel MCUs' flash. The backup does not contain it; the official update reprograms both MCUs
  from `PANELCOM1.mot` and `PANELCOM2.mot` (U-F34).
- A full-chip write of `mtd15_block_all.bin` or `mtd15_block_all.ecc_oob.bin`. A whole-chip image
  combines every problem above (wrong `mtd0` bytes, UBI counters, the live `data` volume, bad-block
  positions) and should never be written.
