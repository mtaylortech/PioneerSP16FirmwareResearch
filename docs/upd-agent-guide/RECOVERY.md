# Revert and recovery: what is known before a unit is touched

Scope: firmware **1.60**, the conservative package layout in [FORMAT.md](FORMAT.md),
and the USB update path. Almost everything here is **static analysis** of the
shipped firmware (updater study, `U-F…`). Nothing has been tried on a physical
unit. Read it as a map of where the risks are, not as a promise of recovery.
See [DISCLAIMER.md](../../DISCLAIMER.md).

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
| Power lost during writing | Not analysed beyond the above. The harness does not model power loss. | Unknown | VALIDATION.md |
| Installed, but `pdj/apl_start` missing or not executable | Boot completes; the application is silently not started ("soft brick") | USB update again (`likely`) | U-F81, U-F84 |
| Installed, but the archive is over a boot limit | Files silently missing after extraction (for example no `apl_start`), as above | USB update again (`likely`); the builder refuses such archives | U-F78, U-F79, U-F82 |
| A startup hook runs in the foreground or never returns | Application launch is delayed or blocked | USB update again (`likely`) | U-F98, HF H11 control |
| A package's `pre_update.sh` sets `need_update_again=true` | Every later update **sleeps with no writes** until the environment is fixed | Needs an environment write: serial or another lever; **not solved** | U-F26, U-F48 |
| Kernel written correctly but does not boot | No automatic fallback | Serial U-Boot or boot-ROM routes only (unproven) | U-F9 |
| Bootloader (mtd0) or panel MCU damaged | Not reachable by the conservative layout; an official ALL update rewrites mtd0 | Serial / boot-ROM only (unproven) | U-F20, U-F34 |

Two rules follow from the table:

- **Never ship a modified `pre_update.sh`, `fw_env.txt` or `release.txt`.** The
  package's own `pre_update.sh` runs as root before any check, and it can
  leave the unit refusing all later updates (U-F45–U-F48). The builder copies
  all three unchanged.
- **Never omit the kernel image.** After a successful update, the bank is
  switched whether or not a kernel was written (U-F35).

## Which package to revert with

| Revert package | For | Against |
|---|---|---|
| Official 1.60 `.UPD` (pinned `ff1cc60c…`) | The vendor's own tested path; restores every component, including the root filesystem and panel firmware | A full update. If the panel selects an "ALL" update it erases and rewrites the bootloader (U-F20, U-F28), as any official update does. It also programs both panel MCUs (U-F34). |
| Reference no-op build (`0f5838eb…`, [tools/upd/README.md](../../tools/upd/README.md)) | Same conservative writes as the custom package: stock kernel to the inactive bank, stock application. No bootloader or panel flash writes. | Itself a custom-built package, accepted only in emulation (HF-F13 Gate A; Gates B/C for equivalent candidates). Never installed on a unit. |

Suggested order for a first hardware session: confirm the official 1.60 update
works on the unit **before** installing anything custom. Then you know the
update gesture, the stick and the vendor path work on that unit. See
[HARDWARE-TESTING.md](HARDWARE-TESTING.md).

## Deeper recovery routes (all physical questions are open)

If the USB updater itself can no longer start (broken bootloader, a kernel that
does not boot, a persistent `need_update_again`), only lower-level routes are
left. None has been demonstrated.

| Route | What is known (static) | Open |
|---|---|---|
| Serial console / U-Boot prompt | Console on `ttymxc0` at 115200. The autoboot abort check is live even with `bootdelay=0`; UART1 RX is pin-muxed. Sending a continuous stream at power-on is the credible way to stop autoboot. (U-F13) | Connector or test point, voltage levels, whether RX is wired |
| U-Boot `download_mode` command | Exists in the shipped U-Boot. It sets boot-mode registers and resets the chip (U-F8). | Whether it reaches the i.MX6 serial download mode on this board; needs an interactive U-Boot first |
| SD card boot | Possible by hand from a U-Boot prompt (`mmc`, `fatload`, `ext2load`); not automatic (U-F9) | Card slot or wiring, a usable image |
| i.MX6 boot-ROM USB download | Supported by the SoC | Boot-mode straps or fuses and USB OTG wiring on this board |
| Factory test mode | Service manual documents HOLD + TRACK + step 1 at power-on ([hardware.md](../hardware.md)) | Not verified on any unit; no code loader documented |

Contributions that settle any of these on real hardware are the most valuable
thing missing ([HARDWARE-TESTING.md](HARDWARE-TESTING.md#what-would-help-most)).
Record them as physical findings for the exact unit, firmware and package.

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
- [ ] You accept that a unit-specific failure may not be recoverable.
