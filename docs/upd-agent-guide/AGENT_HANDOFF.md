# Agent handoff: custom SP-16 `.UPD`, firmware 1.60

Read the active project's governing instructions first, then this document and
[FORMAT.md](FORMAT.md), [PAYLOAD.md](PAYLOAD.md), [WORKFLOW.md](WORKFLOW.md) and
[VALIDATION.md](VALIDATION.md). This handoff does not expand your authorization.

## Goal

Reuse the existing proven packaging path for one small, testable application/startup change.
Produce a private candidate and evidence that its exact bytes pass the full emulation chain.
Prepare public research text separately. A physical unit is the owner's boundary.

## Facts to reuse

- Base is official **1.60**, pinned by hashes, read-only.
- Container is independently sector-encrypted ISO plus a 20-byte tag/version/CRC32 trailer.
  See FORMAT for exact sector/IV/key-input rules; do not invent a signing process.
- Original checker acceptance proves marker/CRC consistency, not decryptability, installation or boot.
- Conservative layout changes only `images/pdj.tar.gz`, retains the stock kernel and supporting
  records, and omits bootloader/panel/rootfs/misc images. Do not omit the kernel: finalization flips banks.
- Compressed application archive must be **<= 4,561,658 bytes**. Modelled tmpfs peak must be
  **<= 129,024 KiB**, including the builder's 2,048 KiB margin. Partition capacity is not the boot limit.
- Strict BusyBox-compatible archive policy applies on every input route. Python extraction and
  `tar` exit success alone cannot certify the tree. Preserve member ownership and executable modes.
- Existing deterministic zlib no-op archive is recorded as 4,558,783 bytes, leaving 2,875 compressed
  bytes; measure the actual new output on the actual toolchain.
- Gate C uses a storage-substituted userspace boot and documented hardware stand-ins. Do not claim
  real NAND, audio, panel, recovery or physical custom-update success from it.
- U-F100 is hot-plug autoexec on firmware **1.5**, with no flash. It is not physical `.UPD` validation.

## Work order

1. Read current owner decisions; verify source pins and authorized output locations.
2. Create a change plan before testing; identify exact intended members and expected behavior.
3. Obtain/verify the authorized payload. In the source workspace, new app copies are owner-built
   under the latest standing decision; packaging and validation can use them read-only.
4. Use the existing `build_candidate.py` (public port: `tools/upd/`; first reproduce the reference
   no-op hash in `tools/upd/README.md`). Use fresh output names.
5. Inspect the candidate by decrypting/parsing its actual output and comparing its ISO/member metadata.
6. Run original-checker Gate A and a matched rejection control, preserving actual-read hashes.
7. Run original-installer Gate B, inspect its full verdict and written-payload replay, and show a
   relevant failing install/control is caught.
8. Boot **that written replay**, verify executable identity and observe the feature with a stock
   control and appropriate feature-specific negative test. Record stand-ins and untested cases.
9. Reconcile worker/critic results according to local rules; never promote a disputed/incomplete
   claim as confirmed. Distinguish a fresh independent run from re-scoring old evidence.
10. Verify base pins again. Freeze candidate hash, manifest, verdicts and limitations. Leave physical
    testing to the owner and publish only allowed research artifacts.

## Stop / do not substitute

- Pin mismatch: abort; do not re-pin an unexplained source change.
- A failing or absent gate: retain its status; do not substitute a no-op or older candidate's pass.
- Tool failure/path refusal: diagnose provenance; do not label it a negative-control pass.
- Oversize/unsupported archive: redesign the payload; do not bypass the envelope.
- Unusable tool or authorization block: record it through the local process; do not route around it.
- Physical-flash tools, serial/device links or raw host disks: stop at the owner boundary.
- No network during a research cycle; no automatic push. Never publish keys, firmware, candidate
  images, extracted binaries, guest disks, framebuffer captures or Ghidra databases.

## Required response from the agent

Report the candidate SHA-256, exactly what changed, Gate A/B/C results and negative controls,
evidence locations, critic independence, missing coverage and physical status. Include a plain
description of what the tests establish. Never use an unqualified “safe” or “works on hardware.”

Use [templates/release-evidence.json](templates/release-evidence.json) as a proposed reporting
format. It does not replace the builder's own manifest or enforce the gates automatically.
