# What a running 1.60 unit looks like: boot, storage, kernel, threads and audio (read-only survey)

On 2026-12-16 one owner's SP-16 on firmware 1.60 was surveyed over the [netdbg](upd-agent-guide/NETDBG.md) root shell,
about 6.5 hours after power-on, with a project loaded and the transport stopped. **Every step was a read**: `cat` and
`dd` of device nodes, `/proc` and `/sys`, one `FBIOGET_*SCREENINFO` ioctl and directory listings. Nothing was written
to flash, eMMC, the U-Boot environment or the application's memory; no process was traced or signalled. All 32
application threads were still running or sleeping at the end, and a final screen grab showed the normal page.

This page answers several rows of [open-questions.md](open-questions.md) (summary at the end). Labels: **HW** = seen
on this unit, **L** = inferred. **Per-unit values are left out**: the MAC address, serial-like data, the unit's
link-local address, host keys, the FAT volume ID, and hashes of partitions that hold per-unit data. The raw survey
files are not published for that reason.

- [Boot: U-Boot environment and kernel banks](#boot-u-boot-environment-and-kernel-banks)
- [Storage: NAND and eMMC](#storage-nand-and-emmc)
- [Kernel](#kernel)
- [The application at run time: threads, cores, priorities](#the-application-at-run-time-threads-cores-priorities)
- [Audio devices](#audio-devices)
- [Interrupts](#interrupts)
- [Memory](#memory)
- [Screen](#screen)
- [Answers to open questions](#answers-to-open-questions)

## Boot: U-Boot environment and kernel banks

| Fact | Label |
|---|---|
| The environment is on `mtd2` (`env`) at offset 0, size `0x20000`, as **a single copy**: no redundant-environment flag byte, and blocks 1–7 of the partition are erased (`0xFF`). The CRC32 of block 0 is valid | HW |
| **Active bank: `kernel_bank=A`.** `bootcmd=run bootcmd_nand`; `bootcmd_nand=run bootargs_base bootargs_nand bootargs_nand_${kernel_bank}; bootm`. `bootargs_nand_A=nand read ${loadaddr} 0x500000 0x500000`, `bootargs_nand_B=nand read ${loadaddr} 0xF00000 0x500000` (5 MiB from the start of `kernel_a` or `kernel_b`), `loadaddr=0x10007fc0` | HW |
| **No automatic fallback.** Nothing in the environment counts boots or switches banks; `bootm` of the selected bank is the only path. This matches the static reading U-F9 in [RECOVERY.md](upd-agent-guide/RECOVERY.md) | HW |
| `bootdelay=0`, `stdin`/`stdout`/`stderr=serial`, `baudrate=115200`, `jtag=on` | HW |
| Version and update state: `release=1.60`, `rev_system=6548`, `rev_app=6550`, `rev_subucom1=Rev.5187`, `rev_subucom2=Rev.3671`, `update_status=success`, `need_update_again=false`, `usb_versionup=off`, `boot_type=normal`, `ubifs_formatted=true`, `ubifs_data_update=false`, `aplstart=on`, `rootfs=nand`, `soft_version=00.00` | HW |
| `partition=` lists the 13 NAND partitions plus the `block_boot`, `block_linux` and `block_all` overlays (sizes in the next section). `mtdids=gpmi-nand`, `lvds_num=1`, `splashimage=0x10000000` | HW |
| Leftover development entries that `bootcmd` never uses: `bootcmd_mmc`/`bootargs_mmc` (`mmcblk1p1`, ext4), `bootcmd_net`/`bootargs_nfs` (TFTP and NFS root at `192.168.1.x`, `nfsroot=/home/iMX6/ltib/rootfs`) | HW |
| `bootargs_base` passes the Ethernet MAC to the kernel (`fec_mac=`); the value is per unit and not reproduced here | HW |
| Kernel command line: `console=ttymxc0,115200 … consoleblank=0 jtag=on ip=none root=/dev/mtdblock5 video=mxcfb0` | HW |
| **Both kernel banks are byte-identical** (the whole 10 MiB partitions). The uImage in each (header plus 4,732,532 data bytes) is byte-identical to the official 1.60 package's `images/uImage` (SHA-256 `267b074e…99cb`), "Linux-3.0.101-2790-gc248ed7", built 2019-09-25 01:28:05 UTC. So a bank switch would today boot the same bytes | HW |
| The bootloader in `mtd0` is the factory build, `U-Boot 2009.08-svn (2016-06-09)`, not the 2019 build in the 1.60 package ([NETDBG.md](upd-agent-guide/NETDBG.md#read-only-flash-backup-recipe)) | HW |

## Storage: NAND and eMMC

| Fact | Label |
|---|---|
| NAND: Macronix MX30LF2G18AC, 256 MiB, 128 KiB erase blocks, 2 KiB pages. 16 MTD partitions from the command line, matching `fw_env.txt`: `boot` 3M, `reserve1` 1M, `env` 1M, `kernel_a` 10M, `kernel_b` 10M, `rootfs` 32M, `pdj` 20M, `data` 20M, `reserve2` 20M, `data_raw` 3M, `reserve3` 10M, `misc` 118M, `reserve4` 8M, plus `block_boot`, `block_linux`, `block_all` | HW |
| `mtd5` (`rootfs`) and `mtd6` (`pdj`) start with gzip magic: they hold **tarballs, not filesystems**. `/` is the RAM `rootfs`, with tmpfs `/etc`, `/var`, `/tmp`, and SquashFS loop mounts for `/usr/lib`, `/usr/share` and `/usr/bin`. So the initramfs `/init` unpacks the system into RAM at every boot | HW / L |
| UBIFS: `ubi11:misc` on `/root/squash_misc` and `ubi7:data` on `/root/data`. Both logged "UBIFS: recovery needed … completed" at boot, which is normal after a power-off without unmount | HW |
| `data_raw` (`mtd9`) is all `0xFF` | HW |
| eMMC: 15,269,888 sectors (7.28 GiB). `mmcblk0boot0` and `mmcblk0boot1` are 8 MiB each, **all zero**, and `force_ro=1` | HW |
| eMMC sectors 1–15 are zero. Partition 1 starts at sector 16 with 15,269,872 sectors, as [storage.md](storage.md#3-emmc-layout-and-the-first-boot-format) predicts | HW |
| **Partition 1 was not made by the unit's own formatter.** The MBR type byte is `0x0B` (FAT32), not `0x83`. The boot sector at sector 16 has OEM `MSDOS5.0`, hidden sectors 16, backup boot sector 6, drive `0x80`, 3008 reserved sectors, 255 heads / 63 sectors per track, FAT size 14,880, label `NO NAME`. That is a Windows-style (computer or factory) format, not the BusyBox `mkfs.vfat` in `apl_start`: **prediction P7 is refuted for this unit** | HW / L |
| Because the MBR and boot sector differ, the SHA-256 of sectors 0–15 is not the predicted `05b2f7ac…` | HW |
| `System/` on the eMMC holds only `data.rsm` (22,924 bytes). There is no `resuming` folder and no `crashed/`: **prediction P2 holds** on this unit at rest | HW |

Whether the unit's first-boot format check passes on such a card, and so whether it would ever reformat it, is not
shown by this; the unit has evidently accepted the existing format.

## Kernel

| Fact | Label |
|---|---|
| `Linux 3.0.101-2790-gc248ed7 #4 SMP PREEMPT Wed Sep 25 10:28:00 JST 2019`, gcc 4.6.2 (Freescale MAD Linaro 2011.07). Modules directory `3.0.101-2790-gc248ed7-svn6406`. Loaded modules: `g_midi2`, `snd_din_midi`, `midi_thru` | HW |
| `/proc/config.gz` is present. **The running configuration is identical to `BUILD/linux-3.0.101/.config` in Pioneer's GPL source release**: 1833 options each, no difference, the body byte-identical apart from the header | HW |
| Key options: `PREEMPT=y` (low-latency desktop preemption, **not** PREEMPT_RT), `HZ=1000`, `HIGH_RES_TIMERS=y`, `NR_CPUS=4`, `STRICT_DEVMEM` off, `FTRACE` off, `KPROBES` off, `PERF_EVENTS=y`, `INITRAMFS_SOURCE="/home/iMX6/ltib/initramfs"` (uncompressed) | HW |
| CPU frequency governor `performance`, 996 MHz; 4 cores online | HW |
| `randomize_va_space=1`: stack and mmap randomised, `brk` not (this is what keeps the [injector's](input-injection.md#the-data-area-0xf6ee00-0x120-bytes) data area at a fixed address) | HW |

**Verdict:** the configuration matches the GPL source, and both banks hold the official 1.60 kernel. Rebuilding the
uImage byte for byte from the GPL source plus `initramfs.tar.gz` has **not** been tried, so successor item 3 in
[open-questions.md](open-questions.md#for-a-successor-picking-this-up) is half done.

## The application at run time: threads, cores, priorities

`EP085_Main_R` runs from `/root/pdj` (the 11.4 MiB executable). Threads, sampled over 11.55 s with a project loaded
and the transport stopped (HW; "CPU %" is of one core, "core" is the affinity mask, and every thread is pinned to
exactly one core):

| Thread | Policy | Priority | Core | CPU % | Voluntary switches/s | Involuntary/s |
|---|---|---|---|---|---|---|
| EP085_Main_R (message thread) | OTHER | – | 0 | 3.7 | 166 | **1314** |
| UIThread (panel I/O) | FIFO | 99 | 0 | 2.3 | 400 | 0 |
| UIThreadTimer | FIFO | 99 | 0 | 0.2 | 66 | 0 |
| Juce ALSA (audio callback) | FIFO | 99 | **1** | **34.6** | 2794 | 0 |
| ALSAInput ×2 | FIFO | 99 | 2 and 3 | 2.5 / 2.4 | 1378 each | 0 |
| AudioWorkerSC3, AudioWorkerSC4 | FIFO | 99 | 2, 3 | 13.5 / 11.4 | 2066 / 2068 | 0 |
| JuceMIDIInput | RR | 99 | 0 | 0.0 | 10 | 0 |
| AudioRenderer | RR | 79 | 1 | 0.0 | 1 | 0 |
| UsbMountManager, UsbCautionMng | RR | 74 | 0 | 0 | 0 | 0 |
| Juce Timer | RR | 69 | 0 | 2.5 | 1481 | 15 |
| ClientSocket ×2, NetworkManager, UsbStorage | RR | 50 | 0 | ≈0 | ≤10 | 0 |
| sample preview | RR | 30 | 0 | 0.1 | 12 | 0 |
| UDP_server ×3 | RR | 30 | 0 | 0 | ≤2 | 0 |
| thumb cache | RR | 20 | 0 | 2.0 | 924 | 7 |
| FlashWriter, Autoip, autoip_recv_arp, SampAdjDMgr, PowerManager | RR | 10 | 0 | ≈0 | ≤5 | ≤7 |
| AudioSrcHelper0, ProjectManager, SharedThread1, AudioEditor, RenderAudioJob | OTHER | – | 0 or 2 | 0 | ≤1 | 0 |

How to read it (L):

- **Core 1** is reserved for the `Juce ALSA` callback, about 35 % busy at idle with a project loaded.
- **Cores 2 and 3** each run one ALSAInput thread and one AudioWorker: the two parallel halves of the audio graph.
- **Core 0** runs everything else: UI, timers, network, USB, the message thread, all device interrupts, and `Xfbdev`.
- The callback waits about 4 times per period (2794 ÷ 689), which fits one wait per stream it serves. The workers wait
  3 times per period and each ALSAInput twice.
- The message thread is preempted about 1300 times a second on core 0 by the FIFO-99 UI threads and the RR timers, so
  GUI work competes with panel I/O on one core.
- All the application's real-time threads are FIFO/RR 99 on a PREEMPT (not PREEMPT_RT) kernel. The kernel threads of
  the panel and codec SPI links (`subucom_spi0.1`, `cdc_spi2.0`) had accumulated minutes of CPU time.
- Every other process is SCHED_OTHER: `udevd` at nice −4, the netdbg `dropbear` at −2, the `loop0`–`loop2` kernel
  threads at −20.

## Audio devices

Four ALSA cards: `ak4458audio`, `ak4452audio`, `gmidi` (the USB MIDI gadget) and `snddinmidi`. Five PCM streams were
running, all opened by the application, **all at 44,100 Hz, period 64 frames, buffer 128 frames (2 periods)**,
interleaved read/write (HW):

| Stream | Channels, format |
|---|---|
| card 0, pcm0 playback, "MasterOut ak4458-0" | **16 channels**, S16_LE |
| card 1, pcm0 playback and capture, "HeadphoneOut & Input ak4452-0" | 2 channels, S24_LE |
| card 1, pcm1 playback and capture, "Send & Return ak4452-1" | 2 channels, S24_LE |

That is 689 periods per second, 1.45 ms per period and about 2.9 ms per buffer (L). It confirms effects hypothesis
**H016** on hardware: one ALSA period is 64 frames, the size of one FX block
([hypotheses](../research-notes/F-effects/hypotheses.md)).

## Interrupts

Rates over the same 11.55 s (HW):

| Source | Rate | CPU |
|---|---|---|
| `sdma` (audio DMA) | 2798/s, about 4 per period | all on CPU 1 |
| `spi_imx` ×2 (the two panel-MCU links) | about 380/s each | CPU 0 |
| i.MX timer tick | 1939/s | CPU 0 |
| `enet` | 19/s | CPU 0 |
| Rescheduling IPIs | about 3450/s each | CPUs 2 and 3 (the worker wake-ups) |
| Timer-broadcast IPIs | 600–840/s | CPUs 1–3 |

## Memory

1 GiB RAM (MemTotal 1,016,612 kB), about 666 MiB free, **no swap**. The application: VmSize 740 MB, RSS 183 MB,
**VmLck 0** (audio memory is not locked). Its mappings include 431 MiB of `[heap]` (tcmalloc) and 248 MiB of anonymous
mappings, mostly untouched given the RSS, plus 21 MiB of ICU data. `/tmp` is a 10 MB tmpfs shared with the system
(HW).

## Screen

See [screen-capture.md](screen-capture.md): `fb0` 800 × 480 RGB565, single buffered, drawn by `Xfbdev`; `fb1` unused.

## Answers to open questions

| Row in [open-questions.md](open-questions.md) | Result |
|---|---|
| Storage: live NAND environment | **Answered (HW):** decoded above; a single non-redundant copy at `mtd2`+0 with a valid CRC. Read over SSH, so no serial console was needed |
| Storage: eMMC boot-area contents | **Answered (HW):** both 8 MiB boot areas all zero, `force_ro=1` |
| Storage: P7 (the predicted boot sector) | **Refuted on this unit (HW):** a Windows-style FAT32 format (`MSDOS5.0`, type `0x0B`, hidden 16, backup 6, drive `0x80`). It does not show whether the unit's own format check passes |
| Storage: P2 (`resuming` absent at rest) | **Confirmed on this unit (HW)** |
| Boot/recovery: A/B rollback | **HW:** bank A active; A and B hold the identical official 1.60 kernel; `bootcmd` has no fallback (agrees with U-F9); `bootdelay=0` |
| Successor item 3: shipped kernels vs the GPL source | **Half answered (HW):** the running configuration equals the GPL `.config`, and both banks equal the official 1.60 uImage. A byte-for-byte rebuild is still open |
| Subsystems: how audio, MIDI, UI and panel share the machine | **Partly answered (HW):** the core split, priorities, wake rates and ALSA geometry above |
| Effects H016 (one ALSA period = 64 frames) | **Confirmed (HW):** period 64, buffer 128, 44.1 kHz on all five streams |
