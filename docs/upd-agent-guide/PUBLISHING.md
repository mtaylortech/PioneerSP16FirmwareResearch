# Publishing the guide to GitHub

This directory is a proposed documentation contribution for
`mtaylortech/PioneerSP16FirmwareResearch`. Publication means source documentation and allowed
research artifacts, not a downloadable firmware image. No remote push is performed here.

## Suggested integration

Keep this directory as `docs/upd-agent-guide/` and add a README link:

```markdown
[Custom .UPD construction and agent handoff](docs/upd-agent-guide/README.md)
```

Existing updater pages should continue to own historical reverse-engineering detail; this guide
coordinates the construction contract and the later feature-building validation work. Cross-link
the two rather than duplicating entire ledgers. Update any existing splash history that implies a
physical `.UPD` flash; [EVIDENCE.md](EVIDENCE.md) gives the correction and its source.

The relative links within this directory are self-contained. The source map intentionally uses
plain relative source locators and finding IDs, because private workspaces are not public URLs.
If matching scrubbed ledgers are integrated, add links to those public paths after checking their
actual filenames and IDs. Do not fabricate GitHub links to private commits or untracked drafts.

## Included artifacts

- Coordinated human-readable specification, workflow, validation contract and agent handoff.
- A machine-readable package contract for constants/policies, with no key material.
- An unfilled release-evidence record and change-plan template.
- A hashed text/tool source manifest for audit identity.

The contract is a proposed interoperability/reporting aid, not a Pioneer format schema. The
release-evidence template has `not_run`/`null` defaults and is not a completed test certificate.
No license is assigned here; apply the target repository's existing documentation policy. If
tool code is subsequently copied, inspect its actual license and dependencies separately.

## Publication checks

- [ ] Retain the 1.60 scope and the distinction between static, emulated and physical claims.
- [ ] Keep U-F100 explicitly limited to hot-plug autoexec on firmware 1.5, with no flash.
- [ ] Check all Markdown links against the destination layout and add the root README link.
- [ ] Inspect the selected diff and exact staged file list, including untracked files; stage only
      this intended documentation contribution and any deliberately reviewed navigation edit.
- [ ] Exclude firmware source packages, keys, decrypted ISOs, extracted trees, patched binaries,
      assembled candidates, guest disks, framebuffer captures and Ghidra data. Git ignore patterns
      are a useful filter, not evidence that a staged change is clean.
- [ ] Exclude private host paths, usernames, access tokens and terminal dumps. The public source
      manifest should contain source IDs and relative paths only.
- [ ] Sanitize any release manifests/logs before copying them: raw build metadata can reveal local
      paths, and run directories contain prohibited binary artifacts alongside useful text evidence.
- [ ] Preserve unresolved coverage and harness qualifications; remove no caveat merely to make
      a release appear complete.
- [ ] Read the target repository's governance and contribution/license conventions. Existing
      publication drafts used disclosure-review annotations; treat them as historical editorial
      context, not proof that today's contribution was already published or reviewed.
- [ ] Perform the maintainer's normal final review before any later publish action.

This preparation does not depend on shipping the private firmware inputs. A public reader can
understand the format and required evidence from the guide; running the examples still requires
the separately supplied inputs and existing tooling.

## Tooling worth extracting in a later code contribution

**Update 2026-12-12:** the trailer inspector, `pdj_strict`, `payload_envelope`, `pdj_tar`, the
deterministic builder, `iso_diff`, a portable Gate A runner, a base-preparation script and a
patch-file tool are now in [`tools/upd/`](../../tools/upd/README.md). The ported builder reproduced
the research's no-op and H22 package hashes. Gate B, its stand-ins and the Gate C routes below
remain to do.

| Group | Reuse value | Work needed before distributing code |
|---|---|---|
| Trailer inspector | Small stdlib-only model and diagnostic | Preserve canonical fields and semantic verdicts; separate inspection from mutation |
| `pdj_strict` | BusyBox-aware archive validation | Keep regression counterexamples, document sample-tested scope and link usability limits |
| `payload_envelope` | Boot compressed/RAM constraints | Separate constants from private rootfs loading; retain calibration evidence and margins |
| `pdj_tar` / deterministic builder | Metadata-preserving repeat builds | Configurable private input layout/pins, version capture, fresh-output behavior and complete layout checks |
| Gate A wrappers | Original-checker execution with actual-read provenance | Replace host-specific VM/path assumptions without losing guest-side identity checks |
| Gate B and stand-ins | Original-installer execution, replay and scored verdict | Port namespaces/shared paths; preserve explicit model bounds and fault tests |
| Gate C routes and scorers | Installed-payload and feature observations | Untangle experiment imports, declare stand-ins, pin expected app and input artifacts, retain failing cases |

Do not describe this guide alone as a portable SDK. A later tool release needs its own code
review, representative validation and licensing check; those changes are outside this
documentation-only contribution.

## Suggested pull-request text

**Title:** Document SP-16 1.60 custom UPD construction and agent validation workflow

**Description:** Coordinate updater and feature-building research into one agent-oriented guide:
container encryption/trailer, metadata-preserving ISO layout, archive/boot limits, existing build
workflow, and Gates A–C evidence requirements. Add a machine-readable contract, source map and
unfilled evidence templates. Correct the hardware-status distinction: the recorded 1.5 hot-plug
autoexec demonstration did not install a custom UPD.

**Validation scope:** Documentation/source cross-checks, contract consistency checks, JSON parsing,
internal-link and publication-content checks. No new firmware build, full emulation run, physical
installation or remote publication is part of this contribution.
