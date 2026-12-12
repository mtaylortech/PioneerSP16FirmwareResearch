---
name: Hardware test report
about: Report installing an official or custom .UPD on a physical TORAIZ SP-16 (Gate D)
title: "[Gate D] <package short hash> on <firmware version>: <result>"
labels: hardware-report
---

<!--
Thank you. Read docs/upd-agent-guide/HARDWARE-TESTING.md and RECOVERY.md first.
Do NOT include your unit's serial number, personal details, the key file or any firmware file.
-->

## Unit
- Firmware before (UTILITY → Version No.):
- Firmware after:
- Hardware revision (only if printed on the unit/box; otherwise "unknown"):

## Package
- File on the stick was named exactly `TORAIZSP16.UPD` (update) or `autoexec.bin` (autoexec): yes / no
- Autoexec only: stick hot-plugged into a running unit? Marker/log file found on the stick afterwards? (paste its text)
- SHA-256 of that file:
- What it is: `autoexec.bin` (no flash) / official 1.60 `.UPD` / reference no-op `.UPD` / other (describe the change):
- Built with (paste the `toolchain` block from `<out>.manifest.json`, if you built it):
- Gates passed **as these exact bytes**: build checks / Gate A / Gate B / Gate C / none

## USB stick
- Size and brand:
- Filesystem: FAT32 / FAT / other:
- Partition table: MBR / GPT / unpartitioned / unknown:

## What happened
- Entry: held MODE + HOLD at power-on? Message shown:
- Messages in order, with approximate times:
- Duration until the success/failure message:
- Power-cycle needed? Boot afterwards: normal screen / logo only / black / other:
- Application running normally? Projects and samples intact?
- Feature observed (if any), and how you observed it:

## Recovery (if needed)
- What you did:
- Did it work?

## Anything else
