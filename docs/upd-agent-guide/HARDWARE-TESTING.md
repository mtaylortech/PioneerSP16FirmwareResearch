# Gate D: testing on a physical unit, and reporting it

Gates A–C run in emulation. Gate D is a person deliberately installing a
specific candidate on their own SP-16 and recording what happened. This
project has **no Gate D result for any custom `.UPD`** yet. Without flashing,
there are two physical records: U-F100, a hot-plug USB autoexec on a firmware
**1.5** unit, and the 2026-12-15 netdbg runs, where host-built autoexec sticks
ran as root five times on a **1.60** unit ([NETDBG.md](NETDBG.md)).

**This project does not ask anyone to test on their own instrument.** The
page is for people who have decided to try anyway, perhaps with a spare or
broken unit, so that what they do is careful and useful to others. If you
want to help without risk, help with emulation and static analysis
([open-questions.md](../open-questions.md)). Read [RECOVERY.md](RECOVERY.md) and
[DISCLAIMER.md](../../DISCLAIMER.md) first. Nothing here is a promise that a
unit can be recovered.

## Start without flashing

Before installing any `.UPD`, you can run your own code on a running unit
**without writing flash**, using the stock USB-stick autoexec path
([AUTOEXEC.md](AUTOEXEC.md)). It is the lowest-risk physical test that exists.
It is also the only one with physical results on record: U-F100 on 1.5 and
the netdbg runs on 1.60 ([NETDBG.md](NETDBG.md)).
Removing the stick and power-cycling returns the unit to stock, unless your
code itself writes to storage.

## If you go on to install packages: a step-by-step ladder

Do one step per session. Go to the next only if the previous one behaved
exactly as expected, and write each step up, whatever happened. Each step adds
one new risk.

| Step | What you install | What it tests | Stop if |
|---|---|---|---|
| A | Nothing installed: an `autoexec.bin` that only writes a marker file to the stick ([AUTOEXEC.md](AUTOEXEC.md)) | That the unit runs stick code on hot-plug, with no flash write | The marker does not appear |
| 0 | Nothing. Back up projects and samples; note the version under UTILITY → *Version No.* | Baseline | You cannot back up |
| 1 | The **official** 1.60 `.UPD` (pinned `ff1cc60c…`), with the vendor's MODE + HOLD procedure | Your stick, the gesture and the vendor path on this unit; puts every component on 1.60 | Any message other than the vendor's success text |
| 2 | The **reference no-op build** `0f5838eb…` ([tools/upd/README.md](../../tools/upd/README.md)): stock application content, conservative layout | The first rebuilt container on hardware: acceptance, decryption, ISO mount, installer, stock kernel bank switch, fixed-length boot read of a rebuilt archive | No success text, or the unit does not boot to the normal screen |
| 3 | Official 1.60 again, then the no-op again | That you can get back and forth both ways | Either direction fails |
| 4 | A **minimal** feature candidate that passed Gates A–C as these exact bytes, for example a startup hook whose result you can see (not console-only output) | One deliberate change | Anything unexpected |
| 5 | Revert with the package from step 1 or 2 | The way back from a feature | — |

Notes:

- Step 2 is the most informative low-risk test the project lacks. It changes
  no feature, but it is the first time a rebuilt container meets real NAND, the
  real `losetup`/AES mount and the real boot-time extraction.
- After a custom package, the unit's *Version No.* is expected to show
  whatever the installed `release.txt`/revision records say. The builder keeps
  these stock, so it should still read 1.60. That has not been checked on a
  unit; please report what you see.
- Time the update: the vendor gives about 2 minutes for the full official
  package. The conservative package writes much less, so expect it to be
  shorter (not measured).

## What to record

Use the issue template **"Hardware test report"** (`.github/ISSUE_TEMPLATE/`).
It asks for:

- unit: firmware version before and after; hardware revision only if printed
  on the unit or the box. **Leave out your serial number**;
- package: SHA-256 of the exact file on the stick, how you built it (builder
  manifest `toolchain` block), and which gates it passed as those exact bytes;
- stick: size, filesystem (FAT32 / FAT), partition table (MBR / GPT /
  unpartitioned) if known;
- every screen message in order, approximate times, and whether a power-cycle
  was needed;
- result: normal boot? application running? the feature visible? Projects
  intact?
- recovery: what you did to get back, and whether it worked.

Photos of screen messages help. Crop out anything personal.

## What would help most

Even a single careful report on any of these settles an open question:

1. ~~**Step A on firmware 1.60.**~~ Done on one 1.60 unit on 2026-12-15
   ([NETDBG.md](NETDBG.md)). A cold boot with the stick already in is still
   untested on 1.60.
2. **Step 2 result** (no-op rebuilt package on real hardware).
3. Whether **MODE + HOLD** produces the USB-update entry consistently, and
   whether it leads to a "USER" or an "ALL" type update. The unit's messages
   may differ between the two. The research could not map the gesture to the
   panel-controller codes (U-F17, U-F28).
4. What *Version No.* shows after a custom package.
5. Whether the unit boots normally after an interrupted update, and whether
   the USB update can be re-entered.
   **Only on a unit you are prepared to lose.**
6. Serial console: where the UART pads are, voltage level, and whether the
   U-Boot prompt accepts input ([RECOVERY.md](RECOVERY.md#deeper-recovery-routes-all-physical-questions-are-open)).
   Receive-only observation carries the least risk.

Record each as a new physical finding, bound to the unit, the firmware version
and the package SHA-256. Do not generalise it to other units or releases.
