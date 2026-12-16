# Building custom Pioneer TORAIZ SP-16 update packages

An evidence-based handoff for AI agents and maintainers working from firmware **1.60**.
**New here? Start with [QUICKSTART.md](QUICKSTART.md).** The tools are in
[`tools/upd/`](../../tools/upd/README.md).
Prepared **2026-12-12, America/Chicago** from two local research workspaces.

The research establishes a repeatable way to assemble a modified `.UPD`, test its acceptance with
the original checker, run the original installer against simulated storage, and boot its installed
application payload in an emulator. Reuse that pipeline rather than rediscovering the container.

**A successful container check is only the first test.** A working candidate must also have a
correct ISO, a boot-compatible application archive, the intended write set, and an observed feature
after installation in emulation. Physical installation and recovery remain separate questions.

## Read in this order

| Page | Purpose |
|---|---|
| [QUICKSTART.md](QUICKSTART.md) | Short human path: inputs, build, check, before-hardware steps |
| [AGENT_HANDOFF.md](AGENT_HANDOFF.md) | Short execution contract and stopping rules for the next agent |
| [FORMAT.md](FORMAT.md) | Exact container, ISO and package-layout requirements |
| [PAYLOAD.md](PAYLOAD.md) | Archive parser, ownership, compressed-size and RAM constraints |
| [WORKFLOW.md](WORKFLOW.md) | Existing toolchain, local build examples and reuse strategy |
| [VALIDATION.md](VALIDATION.md) | Acceptance, write verification, boot evidence and device discovery |
| [RECOVERY.md](RECOVERY.md) | Where the updater lives, failure modes, revert packages and deeper recovery routes |
| [RESTORE.md](RESTORE.md) | Putting a read-only flash backup back, partition by partition (untested): bad blocks, ECC/OOB, `mtd0`'s boot blocks, UBI, the environment |
| [AUTOEXEC.md](AUTOEXEC.md) | The no-flash USB-stick autoexec route: how it works, what ran on hardware, how to build `autoexec.bin` |
| [NETDBG.md](NETDBG.md) | Root SSH on a running 1.60 unit from an autoexec stick (shown on a unit): evidence, safety, read-only flash backup |
| [HARDWARE-TESTING.md](HARDWARE-TESTING.md) | Gate D step-by-step ladder, what to record, what would help most |
| [NATIVE-CODE.md](NATIVE-CODE.md) | What payload code can run on the unit; toolchain status; size limits |
| [EVIDENCE.md](EVIDENCE.md) | Claim-to-source map, corrections, confidence and remaining gaps |
| [PUBLISHING.md](PUBLISHING.md) | GitHub integration and publication checklist |
| [templates/release-evidence.json](templates/release-evidence.json) | Unfilled evidence record for a future candidate |
| [templates/change-plan.md](templates/change-plan.md) | Falsifiable plan before testing |
| [package-contract.json](package-contract.json) | Machine-readable constants and conservative build policy |

## What is established

| Question | Answer | Evidence scope |
|---|---|---|
| Can the stock container be decoded and reproduced exactly? | Yes; null decrypt/re-encrypt round trip is byte-identical. | Confirmed in emulation, U-F54–U-F55 |
| Can a modified container pass the original checker? | Yes; it checks a marker and ciphertext CRC32, with no cryptographic authentication. | Static-source and emulated-runtime, U-F14–U-F18, U-F51–U-F56 |
| Can a smaller, metadata-preserving package be built deterministically? | Yes; the later builder applies a complete layout and guards the payload. | Host implementation and recorded repeat builds, HF-F12–HF-F27 |
| Does the original installer write the intended candidate in the test harness? | Yes, for the recorded candidates and seeded environment; fault controls demonstrate verification. | Emulated-runtime, HF-F28–HF-F33, HF-F48–HF-F52 |
| Can an installed changed app run and demonstrate a feature? | Yes; later work reaches app/UI/feature checkpoints using documented hardware and storage stand-ins. | Emulated-runtime, HF-F92–HF-F95, HF-F103–HF-F106, HF-F151–HF-F156 |
| Has a custom `.UPD` been physically installed in these records? | No physical `.UPD` installation is established by the reviewed records. | Evidence limitation |
| What was physically demonstrated? | Owner-reported USB hot-plug autoexec on a running **1.5** unit; custom drawing while the stock app continued. Nothing was flashed. See [AUTOEXEC.md](AUTOEXEC.md). On 2026-12-15, host-built autoexec sticks ran as root on a **1.60** unit and gave an SSH login ([NETDBG.md](NETDBG.md)); still nothing flashed. | U-F100, physical owner observation; netdbg, physical |

`U-F…` identifies the updater study. `HF-F…` identifies the subsequent feature-building study.
These prefixes are editorial namespaces; original ledger IDs remain unchanged. See
[EVIDENCE.md](EVIDENCE.md) for exact source paths and claim boundaries.

## Three different meanings of “upload”

1. **Build a local candidate:** create a private `.UPD` plus its manifest and test evidence.
2. **Supply a candidate to a physical device:** the owner manually stages a file for the USB updater;
   discovery rules alone do not establish a safe or successful installation.
3. **Publish research to GitHub:** publish documentation and selected original tooling after review.
   The project prohibits publishing firmware, keys, extracted payloads and assembled update images.

This directory is documentation, not a downloadable firmware release. The builder, the checks
and Gate A are published in [`tools/upd/`](../../tools/upd/README.md) (added 2026-12-12; the
reference no-op build reproduces the research hash). The Gate B and Gate C harnesses are still
private research code. Nothing here includes firmware, the encryption key, a patched executable,
an emulator disk or a hardware-flashing utility.

## Status of this synthesis

This is a documentation audit, not a new firmware-validation cycle. Source code, findings and
selected worker/critic handoffs were cross-checked; the pinned source packages and key files in
both workspaces matched before the audit. New full Gate A/B/C runs were not performed for this
document. Historical `confirmed` findings retain their original scope and limitations.

Numeric limits below apply to the pinned 1.60 base. They are not universal SP-16 format standards.
The distinction between a device requirement, conservative builder policy and proposed release
practice is explicit throughout.
