# Validation and upload standards

“Valid” must name the stage it describes. Use separate **built**, **container-accepted**,
**installed-in-emulation**, **feature-observed-in-emulation** and **physically-observed** states.
Gates A–C are the project's minimum emulation chain for a candidate handoff, not a proof that
hardware damage is impossible. Sources and qualifications are mapped in [EVIDENCE.md](EVIDENCE.md).

## Required evidence by stage

| Stage | Positive evidence | Required distinguishing control | Does not establish |
|---|---|---|---|
| Build | Pins match, layout/metadata correct, strict archive and both size bounds pass, reproducible output | Wrong input pin, stale output, metadata or boundary violation is refused | Device acceptance or boot |
| Gate A: acceptance | Original pinned `check_sig` accepts the actual candidate; decrypt/ISO/layout also validated | Changed ciphertext with stale CRC rejected; wrong-key parse failure distinguishes the second check | Correct installation or a functioning feature |
| Gate B: write/verify | Original installer reaches successful finalization; expected simulated targets contain exact images; replay matches candidate tree | Injected write corruption is detected; forbidden/extra write or replay mismatch fails scoring | Physical NAND/ECC/power-fail behavior |
| Gate C: installed feature | Boot from Gate B written payload reaches the specified checkpoint as the intended app/hook, feature-specific oracle passes | Matched stock/no-feature run plus an appropriate failing input/fixture | Real panel, audio, storage or raw-NAND boot fidelity |
| Gate D: physical | Owner's explicit device observation for a named candidate and test | Whatever paired observation the physical test actually performs | Other firmware revisions, other units or untested operations |

An implementation-only test that restates a constant is weaker than executing the original checker,
installer or app. Favor those existing firmware execution routes with independent output checks.
Record when a critic independently re-ran a test and when they only re-scored existing evidence.

## Gate A verdict discipline

| Original checker result | Meaning |
|---|---|
| Exit 0 plus `signature ok. version = ...` | Marker and CRC accepted |
| Exit 1 plus `signature is not found.` | Marker rejection; caller does not proceed |
| Exit 255 plus `sinature error.(...)` | CRC rejection; spelling is the original program's |
| Exit 255 with open/stat/read error | I/O error, not a successful negative-control rejection |
| Wrapper exit 125 / `HARNESS-ERROR` | Infrastructure failure; no acceptance verdict |
| Wrapper exit 2 / refusal | Wrong pin, path, arguments or staging condition; no device verdict |

Do not treat any nonzero exit as proof that the security/integrity check detected a mutation.
Require the expected semantic result. The printed version is not a downgrade barrier.

## Gate B write model

The original installer chooses targets from its mounted image tree and environment. In the
standard harness, `kernel_bank=A` and a stock-layout, already-formatted data environment are seeded.

| Package component | Installer target | In the conservative candidate? |
|---|---|---|
| `u-boot.bin.nand` | `mtd0`, ALL update only | Absent; no bootloader erase/write |
| `uImage` | Inactive kernel bank: `mtd3` for A or `mtd4` for B | Stock; standard seeded harness writes `mtd4` |
| `rootfs1–4.tar.gz` | `mtd5`, offsets 0, 8, 16, 24 MiB | All absent |
| `pdj.tar.gz` | `mtd6` | Intended application archive |
| `*.sfs` | `mtd11`, misc | All absent |
| User-data formatting | `mtd7`, environment/mount dependent | No package-image presence test disables it |
| `PANELCOM1/2.mot` | Panel MCUs | Both absent; programming omitted, mode commands remain |
| Environment | Live environment in `mtd2` | Successful USB finalization still updates environment |

If `kernel_bank` is exactly `B`, the USB updater writes A; otherwise it writes B. The standard
harness's `mtd4` expectation is a consequence of its seeded A state, not a universal partition
choice. The SD/service path is different: it forces ALL and writes both kernel banks. Do not use
its workflow as an interchangeable route for this USB envelope.

Plain NAND downloaders erase a whole partition when the offset is zero, write, then compare
source/readback MD5. One failed verify is retried; continued failure prevents successful
finalization. Individual init/erase/write return codes are not enough: the common operation
primarily trusts the final check. MD5 here checks the simulated write, not publisher authenticity.

Before writes, environment bracketing sets `update_status=failure` and `boot_type=update`.
After all three installer threads succeed, finalization flips the selected kernel bank and sets
success/normal state. `release.txt` is needed before final environment writes; `partition` and
`loadaddr` are drawn from the package's `fw_env.txt`. Keep both stock.

### Gate B PASS contract

The current `gate_b.py` requires all of the following, not just a success phrase:

- Success text, no failure text or checksum-NG, and checksum-OK count matching write operations.
- No forbidden bootloader/rootfs/misc operation; no boot-stream writer operation even when its
  argument list does not name a device. Every write resolves to the expected image/target map.
- Every unselected simulated MTD file remains erased at its expected size.
- Selected MTD files contain the exact source image at the traced offset and erased bytes elsewhere.
- BusyBox replay of this run's written mtd6 matches its candidate's member set, metadata and hashes.
- Final environment indicates success/normal.
- Completion is clean or an intentional quiet-window stop; host timeout is failure even if success
  text was already printed.
- Installed tree, original installer and supplied library identities have not drifted.

`GATE-B: PASS` with exit **0** is success; `GATE-B: FAIL` with exit **10** is failure. Refusals
use **2/3/4** and do not carry a Gate B verdict. Preserve `run.json`, `verdict.json`, replay member
data and the trace privately. Audit/sanitize selected text evidence separately for publication.

### Model limitations that belong in every release record

The harness uses simulated storage files and stand-ins. It does not model physical NAND OOB,
ECC, bad blocks, GPMI/BCH controller behavior, real MTD ioctls, actual UBI on-flash formatting,
live environment CRC behavior, panel electronics or real power interruption. Its seeded mount
success and formatted-data state do not prove data preservation on an arbitrary physical unit.
Its ISO tree is extracted by a userspace reader; an actual kernel AES-loop ISO mount is not
established by this test alone.

## Gate C must test the feature

The available board model cannot expose Gate B's simulated mtd5/mtd6 as real raw NAND to the
stock boot chain. The working route replays those bytes and substitutes SD/ext4 userspace
storage. Later app runs add documented audio, scheduling, backlight and panel stand-ins.

Minimum feature evidence:

1. Link candidate SHA-256 → Gate B run → fixed-length replay hash → app/hook content hash → boot.
2. Verify the intended executable really runs; packaging a patched file while launching stock
   does not qualify. Use a pinned expected app identity, not an unconditional removal of identity checks.
3. Keep the matched stock/no-feature run on the same stand-ins and fixtures.
4. Observe the particular change. Window/liveness checks alone do not prove a label, button
   branch, audio algorithm or file save. Use registered pixel regions, branch/argument observations
   or a numerical/file oracle appropriate to the feature.
5. Confirm meaningful negative cases fail the relevant check. Declare coverage that was not reached.
6. Record observers and their perturbations. Host elapsed time is not guest timing; breakpoint
   placement and excessive concurrent boots can change scheduling results.

The later H73 NORMALIZE record illustrates the required precision: the packaged app is proven,
the save and leave/re-enter behavior is observed in emulation, but a track-switch scenario was
not reached. That unresolved case must not disappear behind a single green badge.

## Device-side USB discovery requirements

The following are **located in the 1.60 update scripts**, not a new hardware test (U-F17):

| Item | Located behavior | What an agent should preserve/report |
|---|---|---|
| Filename | Looks for `TORAIZSP16.UPD` or an `apl*h.bin` alternative | Use `TORAIZSP16.UPD` as the canonical owner-staged update name; descriptive build names are local labels |
| Directory | Script tests the file at the mounted USB volume root | Candidate intended for discovery must be at that root, not inside an extra release folder |
| Filesystem | Mounts `vfat` | The vendor guide requires FAT or FAT32 on a USB mass-storage device; do not assume exFAT/NTFS works |
| Device path | Tries first partitions `/dev/sd[a-e]1`, then raw `/dev/sd[a-e]` | This is script behavior, including an unpartitioned-volume fallback; no precise capacity/partition-table compatibility claim is established |
| Entry trigger | Panel-MCU-derived `usb_versionup` enables the update path | Vendor procedure: hold **MODE + HOLD** at power-on, release at *"Connect USB storage device into top USB slot"*, then insert the stick ([RECOVERY.md](RECOVERY.md#how-the-official-update-starts-vendor-procedure)). Which panel-MCU code that gesture sends, and whether it selects a USER or ALL update, is not traced |
| Integrity chain | Marker/CRC, then decrypt and mount ISO, then original installer | Filename recognition does not bypass any later requirement |

An official source archive named `TORAIZSP16_ver160.UPD` and a local candidate named
`candidate.UPD` are **not** the filename the script searches for. An owner would stage an
identical copy under the canonical name and verify its hash. No USB formatting, copying to a
mounted device, updater key sequence, physical tool invocation or flash operation is performed
by this documentation workflow.

These records do not establish an exhaustive supported USB capacity list, required MBR versus
GPT layout, the installation duration of a custom package (the vendor gives about 2 minutes for
the full official one), or a proven recovery procedure. The button combination is the vendor's
MODE + HOLD (above).
Verify such details separately before a physical procedure; do not invent them from memory.

## Recovery is still separate

There is no demonstrated automatic fallback from a kernel that verifies but fails to boot.
U-Boot is single-shot in the studied configuration; rootfs is not redundant. A failed kernel
write leaving the old bank selected is a narrower protection, not a general recovery promise.
Serial/boot-ROM/service possibilities are partly characterized statically, not proven recovery
for a physical custom-package failure.

For an eventual owner-run physical test, record the emulation evidence, tested candidate hash,
known recovery limitations and independently established revert/recovery plan. Keep hardware
results as new physical findings for the exact device, firmware and candidate tested.
