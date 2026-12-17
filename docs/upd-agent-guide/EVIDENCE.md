# Evidence map and reconciliation notes

Audit date: **2026-12-12, America/Chicago**. This map pre-dates the 2026-12-15/16 sessions on a
1.60 unit. Their results are cited where they are described, not re-audited here: autoexec, root
SSH and the flash backup in [NETDBG.md](NETDBG.md) and [AUTOEXEC.md](AUTOEXEC.md); the live boot
environment in [system-survey.md](../system-survey.md), cited from [RECOVERY.md](RECOVERY.md). This synthesis references two private research source
trees without reproducing firmware or requiring their private host paths in public documents.

- **U**: updater/acceptance/write/boot study. Local ledger IDs `F1`–`F100` become `U-F1`–`U-F100` here.
- **HF**: subsequent feature-building study. Local IDs `F01`–`F156` become `HF-F01`–`HF-F156` here.
- **R**: recovery and restore study (2026-12-16). Findings `R-F01`–`R-F23` are published in full in
  [research-notes/R-recovery/findings-ledger.md](../../research-notes/R-recovery/findings-ledger.md), with how to
  re-derive each from the firmware or a backup.

`confirmed`, `likely` and `guess` preserve source qualifications. A confirmed static reading is
not a physical observation. Describing host tooling adds no device claim. Some historical ledger
rows combine scopes with explicit subclaim qualifications; consult their text rather than
flattening the row into a stronger single claim.

## Source identities

The companion [source-manifest.json](source-manifest.json) records source IDs, relative paths,
SHA-256 hashes of reviewed text/tool files, and the source trees' local Git HEADs at audit time.
**Working-tree file hashes are authoritative for this audit**: some publication drafts were
untracked and are not represented by HEAD alone. A commit identifier does not prove that every
reviewed file was committed there. The private source text is not bundled here.

All paths below are **relative to source U or HF**, not links to files included in this guide.
They are retrieval instructions for an authorized agent with the original research tree.
Original firmware script line numbers refer to that identified firmware's script, not these pages.

## Claim-to-source index

| Claim / section | Primary source locators | Scope and limits |
|---|---|---|
| Official source identities | HF `docs/inputs.md`; `harness/lib/build_candidate.py:58`; U `docs/inputs.md` | Input identity; key contents excluded |
| Tag, trailer layout, CRC, version not gated | U findings F14–F18, F51–F53; HF `harness/lib/upd_trailer.py:1`, `upd_crypto.py:85` | Static reading plus original checker in user-mode emulation |
| Sector encryption and raw key-file handling | U `tools/decode/upd_encrypt.py:1`, F54–F55; HF `harness/lib/upd_crypto.py:46`, `:64` | Independently implemented inverse reproduces stock bytes |
| Filename, vfat, partition/raw-device fallback and trigger | U F17; `experiments/H7-container-gate-160-20261116/HANDOFF.md`, Worker G6 / Critic G6; HF `docs/candidate-layout.md`, Deployment naming; firmware `mount_usb.sh:12,18,37,44` | Located static behavior; exact panel trigger unresolved |
| ISO preservation and complete layout | HF F12–F16; `docs/candidate-layout.md`; `harness/lib/build_candidate.py:68`, `:200` | Implemented/tested conservative recipe, not every field proven mandatory |
| Null container round trip and metadata-only edit | U F55–F56; `experiments/H4-null-diff-roundtrip-160-20261116/HANDOFF.md` | Earlier in-place edit; later HF work adds remastering |
| Kernel-bank flip and stock env requirement | U F24, F35, F38, F50; original `update` finalization at virtual address `0xcdf8` | Static-source; live unit environment unknown |
| Stock kernel and U-Boot read bound | U F27; stock `fw_env.txt` boot command analysis | 4,732,596-byte stock kernel; 5 MiB read limit |
| Omitted image behavior and residual writes | U F19–F38, F42–F44; HF F16 | Absence skips programming; panel commands and env/data effects remain |
| Fixed application read and extraction error handling | U F78–F79; HF F17–F18; firmware initramfs `/init:10,311,327,329,339–345` | Read length static; truncation/corrupt extraction reproduced in emulation |
| Tmpfs model and calibration | U F82; HF F19; `harness/lib/payload_envelope.py:59`, `:82`, `:141` | Numerical calibration confirmed; index-page mechanism qualified `likely` in F19; model has omissions |
| Archive metadata-preserving rewrite and gzip | HF F15, F21; `harness/lib/pdj_tar.py:77`, `:128` | Host builder; GNU compression invokes the configured VM |
| Strict archive policy and parser disagreements | HF F20, F23–F27; `harness/lib/pdj_strict.py:88`, `:216`; `experiments/H05-pdj-strict-tree-160-20261117/HANDOFF.md` | Later H05 supersedes earlier containment claims; sampled BusyBox agreement, not universal proof |
| Stale-output refusal and deterministic baseline | HF F12, F21, F27; `harness/lib/build_candidate.py:108`, `:261` | Host implementation; hardlink/output-transaction limitations remain |
| Gate A actual-read provenance | HF F08–F11; `harness/lib/gate_a.sh`; `harness/lib/vm_mirror.sh` | Guest-side hash/staging fixes host/VM path mismatch; qemu/sysroot still not fully pinned |
| Original installer write/verify control | U F61, F66–F73; `experiments/H4-gateb-writeverify-160-20261116/HANDOFF.md` | File-backed emulation, no real NAND |
| Later candidate install and replay | HF F28–F33; `harness/lib/gate_b.py:514`, `:766` | Original installer; userspace ISO extraction and simulated tools |
| Gate B semantic verdict and modelled state | HF F48–F52; `harness/lib/gate_b.py:118`, `:877`, `:991`; H17 verdict experiment | Standard seeded A-bank/formatted-data state; timeout is failure |
| Boot from written replay | HF F55–F57; `experiments/H11-startup-hook-160-20261118/h11_gate_c.py`; `harness/lib/gate_c_pdj.py` | SD/ext4 storage substitution; absent payload control |
| Board model cannot boot these backing files as raw NAND | U F74–F82, especially F77; HF F55 | GPMI/BCH/OOB/MTD missing from current route |
| Patched app identity and checkpoint | HF F92–F95; `experiments/H39-patched-app-checkpoint-160-20261118/h39_gate_c.py`; `experiments/H39-owner-patched-checkpoint-160-20261118/HANDOFF.md` | Runner and evidence are in different H39 directories; recorded boot batch partly re-scored rather than independently re-booted |
| App timing and window scorer limitations | HF F84–F91, F96–F98; `experiments/H36-timing-settle-160-20261118/h36s_gate_c.py`; H40 window scorer | Keep S2A timing stand-in and controls; nonblank window is not feature proof |
| Label/input/long-press examples | HF F103–F120; H23 label, H43 panel, H61 long-press handoffs | Feature-specific observations; scope/coverage restrictions retained |
| Later NORMALIZE package | HF F151–F156; `experiments/H73-normalize-gate-c-160-20261119/HANDOFF.md` | Gates A–C recorded; track-switch scenario not reached |
| Native helper ABI and Python runtime | U F87, F97 | Static ABI; Python 2.4 hook usable in emulation |
| Startup execution point and blocking control | U F83–F84, F95–F98; HF H11 | Script inside installed pdj; foreground control blocks launch |
| Physical autoexec result | U F100, owner report recorded in ledger; U publication updater README | Firmware 1.5, hot-plug only, no `.UPD` installation; report not independently repeated in this audit |
| Official update procedure: FAT/FAT32 stick, `TORAIZSP16.UPD` at root, MODE + HOLD at power-on, about 2 min, messages | AlphaTheta *TORAIZ SP-16 Firmware Update Guide*, <https://support.alphatheta.com/en-US/articles/4414382699929>, read 2026-12-12 | Vendor documentation for the official package; gesture-to-MCU-code mapping not traced (U-F17, U-F28) |
| Updater location, failure modes and recovery routes ([RECOVERY.md](RECOVERY.md)) | U F8–F13, F15–F16, F20, F23, F26, F28, F32–F36, F45–F49, F78–F84 | Static-source except where marked; no physical recovery demonstrated |
| USB-stick autoexec route ([AUTOEXEC.md](AUTOEXEC.md)) | U F85, F91–F94, F99, F100 (+ proof-file corroboration); U experiments H30, H33, H34; HF F05, F34–F47, `docs/autoexec-slot.md`; 1.60 rule `c31d3e9e…` and script `9a23060f…` re-read 2026-12-12; device-built images `b212cb05…`, `1f3783b7…`, `73a14f6e…` decrypted and re-encrypted byte-identically with `upd_crypto` 2026-12-12 | Physical on a 1.5 unit (hot-plug only) and, with host-built images, on a 1.60 unit (2026-12-15, [NETDBG.md](NETDBG.md)); emulated on 1.60 |
| Restoring a flash backup ([RESTORE.md](RESTORE.md)); power loss by stage, `need_update_again`, a lost environment, U-Boot and boot-ROM routes ([RECOVERY.md](RECOVERY.md), 2026-12-16 additions) | R-F01–R-F23; U F2, F10, F19–F21, F26, F28, F47; firmware initramfs `init`, `pre_update.sh`, `apl_start`, `bin.sfs` listing; one owner's backup | Static-source, offline-backup and patched user-mode emulation; R-F02, R-F19, R-F20 physical-unit; **no recipe tried on hardware**; independently reviewed once, before R-F20 and the numbered ledger were added |
| What payload code can use on the unit ([NATIVE-CODE.md](NATIVE-CODE.md)) | U F60, F64, F86–F88, F90, F95, F97, F98; HF F03, F05, F06 | Static inventory plus emulated hook runs |
| Public port of the build tools ([tools/upd/](../../tools/upd/README.md)) | Port of HF `harness/lib/*` (2026-12-12); reference rebuilds on Linux arm64 reproduced no-op zlib `0f5838eb…`, no-op GNU `1fc588df…` and H22 `dde49231…` | Host build only; the startup-hook example hashes are build outputs, not gate results |
| Current permissions and handoff limits | HF `AGENTS.md`, `CLAUDE.md`, `OWNER-DECISIONS.md` decision 6 final update | Local governance; not portable firmware requirements |

## Reconciled contradictions and stale summaries

| Earlier or loose statement | Accurate interpretation used here |
|---|---|
| The splash was “flashed and confirmed” | U-F100 documents hot-plug autoexec on 1.5; nothing was flashed. Later project introductions overstate this history. |
| “The device accepts our rebuilt package” | Original acceptance/installer programs accept the candidate **in emulation**. No physical custom `.UPD` installation is established. |
| App always crashes in emulation | True of the earlier unassisted route; later HF work reaches app/UI and behavior checkpoints using declared stand-ins. |
| Remastering/size-changing edits not tested | True of U-F56's earlier experiment; later HF-F12–F16 implement/test remastered candidates. |
| Gate B needs `nandsim` | An early setup note proposes it; the working `gate_b.py` uses file-backed devices and tool stubs. Do not install an unneeded module to follow that stale note. |
| The whole `LIVESAMPLER` marker is checked | Original checker compares four bytes; builders should still emit the canonical complete tag. |
| A changed trailer version upgrades the OS | It changes displayed checker text, not app features or installed release/revision records. |
| `check_sig` exit 1 is acceptable | Its caller proceeds only on zero; the checker usage wording is misleading. |
| Only `mtd6` is written | The envelope also writes the inactive stock-kernel bank and finalizes environment; mtd7 formatting is state-dependent. |
| No panel image means no panel interaction | Programming is omitted, but panel mode/query/reset commands remain. U-F44 is bounded static analysis of those commands. |
| The update-entry gesture is unknown | The vendor guide gives MODE + HOLD at power-on. What remains unknown is the panel-MCU code it produces and the update type it selects. |
| Bank B / mtd4 is always the target | Only in the standard harness seeded with A; the inactive-bank rule depends on environment. |
| 20 MiB application partition means comparable payload capacity | Normal 1.60 boot reads only 4,561,658 compressed bytes. |
| Passing compressed size is enough | Compressed size and tmpfs peak are independent bounds. |
| Strict parser establishes arbitrary tar safety | H03 had counterexamples; H05 tightened policy. Current agreement is sampled and some contained links can still be unusable. |
| Tar exit 0 proves complete extraction | Corrupted/truncated archives can report zero and omit the app launch script. Compare the actual tree. |
| Gates A–C guarantee no device damage | They establish bounded emulated results. Physical NAND, panel, recovery and power-fail behavior remain unproved. |

## Residual gaps relevant to future agents

- **Packaging provenance:** dependency versions are not fully locked; Gate A does not hash every
  loaded sysroot library or the VM emulator executable. Capture more provenance for future releases.
- **Output isolation:** the builder checks fresh paths and renames individual `.partial` outputs,
  but a multi-file build is not one atomic transaction. Treat all required outputs and successful
  completion as necessary. Its base-path protection is not hardlink-aware; never create aliases to
  protected files. The `.UPD` build path is not a general filesystem-security boundary.
- **Archive policy:** HF H07 records unresolved symlink usability and a missing test that kills a
  mutant removing the regular-file trailing-slash refusal. The implementation contains the refusal;
  incomplete test coverage does not mean that invalid form is accepted by policy.
- **Boot harness:** HF H32/H38 record restrictions that blocked some independent critic re-boots;
  re-scoring remains weaker evidence than a new run. Keep provenance explicit.
- **Scorer correctness:** HF H47/H49/H58 and later follow-ups cover candidate/build-input pins,
  semantic FAIL versus exit status, preregistration/tool hashes and residual observer gaps. Do not
  infer all of these were resolved because a feature was delivered.
- **Physical path:** the panel-MCU code behind the vendor's MODE + HOLD entry, actual ISO loop-mount behavior for the rebuilt
  candidate, hardware writes/boot/audio/panel, power-fail survival and usable recovery need separate
  evidence. These are not questions a source-only documentation audit can settle.
- **Feature coverage:** HF H73's track-switch scenario was not reached, and further v1.1 paths remain
  deferred. Cite the exact tested behavior rather than describing all editor transitions as proven.

## What this audit checked

Read the governing rules, source identities, package builder, crypto/trailer helpers, payload
parser/envelope, Gate A/B implementations, ISO diff, relevant publication drafts, selected ledger
rows, and selected worker/critic handoffs. Reconciled sources in the direction of narrower
supported claims. Source inputs were hash-checked without exposing their contents.

Documentation checks are recorded separately in the local audit note. This audit does not add
new experimental findings, edit existing ledgers, re-run full emulation, build a firmware image,
test a device or publish to a remote repository.
