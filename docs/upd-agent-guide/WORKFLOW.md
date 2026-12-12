# Reusing the established build pipeline

These are **host commands**, not commands for a physical SP-16. The build, inspection and Gate A
tools are published in [`tools/upd/`](../../tools/upd/README.md) (public port, 2026-12-12) and
read your own inputs from `$SP16_BASE`. The Gate B and Gate C commands in §7–§8 are the
**private research harness**, shown so a successor knows what was run; they are not in this
repository yet. Sources: HF-F08–HF-F33, HF-F48–HF-F57, HF-F92–HF-F95,
HF-F151–HF-F156 and the current tool implementations.

## 1. Preconditions

Read the active workspace's governance and owner decisions first. The source workspace keeps
the pristine firmware under `base/`, outputs under `builds/`, and experiment work under
`experiments/<id>/`. Other research workspaces are read-only references. Do not move old
permissions or device authorization from one project into another.

Required prepared environment:

- Owner-supplied pinned 1.60 `.UPD` and key; derived ISO and extracted files made with
  `tools/upd/prepare_base.py` (it checks every pin).
- Python environment with `cryptography` and `pycdlib` for building and ISO inspection. The larger
  research requirements also include Capstone, Unicorn, LIEF and pyelftools for analysis work.
- For Gate A: Linux with `qemu-arm` and the sysroot from `prepare_base.py --sysroot`
  (`tools/upd/gate_a.sh`). For Gate B: the private harness wrappers. Set up dependencies before an offline cycle.
- For Gate B: file-backed storage stubs, original installer and BusyBox, framebuffer shim,
  namespace/chroot support, and the seeded test environment.
- For Gate C: the project's existing `qemu-system-arm` build and experiment-specific kernel,
  rootfs, storage builder, stand-in manifest and scorers. Generic upstream QEMU is not established
  as a drop-in replacement by these records.

The public builder reads its pins from `tools/upd/sp16base.py`; the port was tested on Linux
(2026-12-12) and the research copy ran on macOS. Its GNU gzip route uses the host `gzip`. The private validation harness still contains host/guest
shared-path assumptions. Port these intentionally and revalidate provenance.
Dependency requirements are not version-locked; capture actual versions in each release record.

In the source workspace, the latest standing owner decision makes production of new patched
app copies an owner step. Agents may design/verify patch tools and package an owner-provided
copy. This is a local authorization rule, not a `.UPD` format limitation. Consult the current
decision before attempting an app patch; this documentation is not permission to bypass it.

## 2. Write a small change plan first

Use [templates/change-plan.md](templates/change-plan.md). Specify:

1. Exact source pins and the member(s) intentionally changed.
2. Expected member hashes, metadata deltas, compressed size and RAM headroom.
3. An observable feature result, stock/no-feature control and at least one deliberate failure.
4. Gate A/B/C tooling and the exact limitations of each observation.
5. Candidate/output identities that will tie every test to the same bytes.

Reuse confirmed container and envelope findings. Investigate a new packaging hypothesis only
when a concrete change needs it. A feature's functional correctness is still new evidence even
when the packaging method is established.

## 3. Establish a no-op baseline

From a checkout, with `SP16_BASE` prepared:

```sh
python3 -I tools/upd/build_candidate.py --print-layout

python3 -I tools/upd/build_candidate.py \
  --out builds/example-baseline-01/candidate.UPD \
  --gzip zlib --keep-iso

python3 -I tools/upd/iso_diff.py \
  builds/example-baseline-01/candidate.UPD \
  --layout builds/example-baseline-01/candidate.UPD.manifest.json
```

These example output names must be unused. The builder emits the `.UPD`, its
`.UPD.manifest.json`, and optionally `.UPD.iso`. It refuses if **any** of those outputs or their
`.partial` files already exists, including dangling symlinks. Exit **3** is `REFUSE-STALE`;
exit **2** is another build refusal. Choose a new output name rather than overwriting evidence.

The recorded zlib no-op package was **19,636,244 bytes**, including the trailer, SHA-256
`0f5838eba004b9f00b55ae651ff12b402a83ba710ae915708cd0dad995a95b4c`; its ISO was **19,636,224
bytes**, SHA-256 `b71449293c2a7f6ad538e2d814ca30d6d96c90823195c5fef9f77f36c4f575d4`. The public
port reproduced both on 2026-12-12 ([tools/upd/README.md](../../tools/upd/README.md)). These are baseline observations, not fixed required custom-package lengths.
The reconstructed application content is stock even though compression and omitted ISO records
make the outer package differ substantially from the official full update.

Two builds should be byte-identical with the same pinned inputs and toolchain. If they are not,
explain the source of nondeterminism before proceeding. Do not force a historical truncated
hash to match by discarding new discrepancies.

## 4. Build one intended payload change

For a separately supplied and hash-verified application copy (for example made with
`tools/upd/apply_app_patch.py` from a `patches/*.json` file):

```sh
python3 -I tools/upd/build_candidate.py \
  --out builds/example-feature-01/candidate.UPD \
  --gzip zlib --keep-iso \
  --pdj-replace pdj/EP085_Main_R=private/EP085_Main_R.h22
```

The supplied file must exist; the command does not create or authorize the app patch. The
builder automatically applies the layout and checks the exact compressed archive for strict
parser compatibility, fixed-read size and estimated tmpfs peak before writing output.

Other implemented input routes:

| Option | Meaning | Important constraint |
|---|---|---|
| `--pdj-replace MEMBER=FILE` | Replace existing member content | Use exact `pdj/...` member names |
| `--pdj-chmod MEMBER=OCTAL` | Change an existing member mode | Must pass strict mode policy; intentional metadata change needs justification |
| `--pdj-add MEMBER=FILE:OCTAL` | Add a regular file | Parent dirs must already be declared; long names causing GNU headers are refused |
| `--pdj-tarball FILE` | Use an independently prepared archive verbatim | Cannot combine with member-edit options; same envelope guards apply |
| `--gzip zlib` | Host deterministic gzip route, default | Recorded baseline leaves 2,875 compressed bytes |
| `--gzip gnu` | Host GNU gzip route (the research used a VM) | No-op reproduces the stock archive with zero compressed headroom (GNU gzip 1.14 in the research; 1.10 also reproduced it on 2026-12-12) |
| `--version TEXT` | Set at most five printable ASCII trailer bytes | Does not alter app/version records; default is `1.60` |
| `--keep-iso` | Retain private plaintext ISO for local inspection | Never include it in the public documentation repository |

The public CLI has no envelope bypass. Internal test-hook parameters in library functions are
not a supported production escape hatch. Keep production and negative-control outputs separate.

## 5. Inspect what was actually built

```sh
python3 -I tools/upd/iso_diff.py \
  builds/example-feature-01/candidate.UPD \
  --layout builds/example-feature-01/candidate.UPD.manifest.json \
  --tsv builds/example-feature-01/iso-diff.tsv \
  --extract-pdj builds/example-feature-01/packed-pdj.tar.gz

python3 -I tools/upd/pdj_tar.py diff \
  "$SP16_BASE/extracted/images/pdj.tar.gz" \
  builds/example-feature-01/packed-pdj.tar.gz

python3 -I tools/upd/payload_envelope.py \
  builds/example-feature-01/packed-pdj.tar.gz

python3 -I tools/upd/upd_trailer.py verify \
  builds/example-feature-01/candidate.UPD
```

Require `RESULT: PASS`, zero ISO/layout violations, and only the intended application member
delta. `iso_diff.py` needs the explicit `--layout` argument: without it, omitted files and an
intended payload replacement are compared as unexpected changes to a full stock ISO.
`pdj_tar.py diff` returns **1 when members differ**, which is expected for the planned feature:
inspect the reported differences against the plan rather than treating every exit 1 as a build
failure. A no-op member comparison should return 0 with `MEMBER-DIFF: EMPTY`. A changed member
with unexpected ownership/mode or extra changed members is still a failure of the change plan.
The host trailer helper **predicts** the device checker; it does not replace running the
original `check_sig`. `CD001` alone is also insufficient: parse the ISO and verify every expected
entry, data hash and relevant metadata.

The build manifest describes inputs and outputs. It is not a Gate A/B/C result or an approval
record. Read it against independently extracted output bytes, not just the builder's log.

## 6. Gate A with the original checker

`prepare_base.py --sysroot` extracts the pinned `pdj/versionup/check_sig` and the ISO's `/lib`
tree into `$SP16_BASE/extracted/`. On Linux with `qemu-arm` installed:

```sh
tools/upd/gate_a.sh builds/example-feature-01/candidate.UPD
python3 -I tools/upd/upd_trailer.py xor builds/example-feature-01/candidate.UPD \
  -o builds/example-feature-01/NEGATIVE-stale-crc.UPD --offset 100 --value 1
tools/upd/gate_a.sh builds/example-feature-01/NEGATIVE-stale-crc.UPD
```

Require **exit 0 and `VERDICT: ACCEPT`** for the candidate. Require **`VERDICT: REJECT(255)`** for
the matched copy with one ciphertext byte changed and the CRC left stale, not a tool error
(`HARNESS-ERROR`, exit 125). Keep that negative copy private and clearly labelled invalid.

The public `gate_a.sh` copies the checker and the package into a private temporary directory,
hashes the exact bytes the checker reads and rehashes them afterwards. It refuses a checker whose
hash is not the pinned 1.60 binary. The research version did the same across a macOS/Linux VM
boundary (HF-F11). Neither version pins the `qemu-arm` binary or the sysroot libraries; record
them yourself.

## 7. Gate B with the original installer (private research harness)

Not yet published; see [PUBLISHING.md](PUBLISHING.md#tooling-worth-extracting-in-a-later-code-contribution).
The commands below are the research harness's, kept so the procedure and its verdicts are documented.

```sh
.venv/bin/python -I harness/lib/gate_b.py run \
  --candidate builds/example-feature-01/candidate.UPD \
  --out experiments/example/scratch/gate-b-good

.venv/bin/python -I harness/lib/gate_b.py verdict \
  experiments/example/scratch/gate-b-good
```

Require **exit 0 and `GATE-B: PASS`**. An existing completed run can be re-scored, but a re-score
is not an independent install run. New run outputs must be absent or empty and meet the harness's
shared-path policy. Keep them inside the project for the most compatible Gate A/B/C path.

A relevant deliberately failing install run is:

```sh
.venv/bin/python -I harness/lib/gate_b.py run \
  --candidate builds/example-feature-01/candidate.UPD \
  --out experiments/example/scratch/gate-b-corrupt-write \
  --fault-dev /dev/mtd6 --fault-at 1000
```

Here `/dev/mtd6` is a **selector for the harness's simulated file-backed device**. This command
does not authorize a real MTD operation. Require the faulty run to fail; inspect readback failure,
retry, skipped successful finalization and unchanged selected bank. Do not call the physical
flash tools directly on the host.

## 8. Gate C from Gate B's written bytes (private research harness)

Use the **written mtd6 replay/cut** from the successful Gate B run as input to the appropriate
boot harness. Do not feed it the original source archive while claiming to have booted installed
bytes. Check the replayed app hash against the intended app before booting.

There is no single universal Gate C command for every feature. Reuse the route matching the
feature and inspect its CLI and stand-in manifest before running:

| Feature class | Existing route to reuse | What must be observed |
|---|---|---|
| Startup script/payload | H11 startup-hook runner plus `gate_c_pdj.py` | Payload executes from installed replay; no-payload control does not; app-launch checkpoint retained |
| Startup drawing | H29 banner runner/reference scorer | Expected pixels in the registered region, matched no-feature control |
| Patched app startup | H39 runner/identity wrapper with H36 timing route | Intended running app, liveness, UI checkpoint and timing |
| App text/UI change | H23 label route plus H40/window diff | Change in preregistered region with intended app identity |
| Long press/input | H43 panel stand-in and H61 long-press route | Decoded input reaches intended branch; stock/short/bad-frame controls distinguish behavior |
| Save/NORMALIZE behavior | H66/H67 fixture/save route, then H73 v1.1 route | File output and app state satisfy the functional oracle and regression cases |

Exact experiment directory names and known limitations appear in [EVIDENCE.md](EVIDENCE.md).
The emulated SD/ext4 userspace substitute is not proof of real raw-NAND bootability. Keep
emulation-only stand-ins out of the production payload.

## 9. Freeze evidence and hand off

Fill [templates/release-evidence.json](templates/release-evidence.json) from observed results.
Store a private candidate and manifest with its final hashes; verify that the delivered bytes are
identical to the tested bytes. Include controls, tool hashes, environment, coverage limits and
the pending physical step. Verify pristine source inputs again. Do not mark unfinished gates as
passed because an older candidate passed them.

## Troubleshooting without repeating the research

| Symptom | Likely first check / established explanation |
|---|---|
| `REFUSE-STALE` | Choose fresh output paths; an earlier output/manifest/ISO/partial or dangling symlink exists |
| Host trailer passes, original checker fails | Check checker identity, guest-visible candidate hash, raw result/message and path provenance |
| Checker accepts, decrypt/parse fails | Wrong key handling, CBC spanning sectors, wrong IV numbering, bad body alignment, non-ISO plaintext |
| ISO parses but installer cannot run | Executable bits, Rock Ridge metadata, missing stock libs/GUI or host-extracted ownership drift |
| Builder refuses a small added file | Measure final gzip length; GNU baseline has zero headroom; check long names/parents/modes |
| Gate B succeeds but boot loses files | Fixed read length, tar parser mismatch or tmpfs exhaustion; installer verification does not test these |
| Archive extraction exits 0 but app is absent | Compare extracted member set and executable `apl_start`; tar exit status is unreliable |
| App crashes with missing ALSA hardware | Use documented audio/scheduler/backlight stand-ins and a matched stock control; do not patch the payload to hide an emulator defect |
| Generic UI scorer passes but feature is unproved | A drawn window is not a content/behavior oracle; verify intended region/input/output |
| Old Gate C runner returns 0 while logs say FAIL | Inspect semantic verdict as well as status; H49 records a historical exit-code defect |
| VM input path appears correct but results disagree | Guest and host may see different bytes at the same path; preserve actual-read hashing |
| Install attempts user-data formatting | Review modelled/live environment and mount result; omitted image files do not disable the data downloader |
