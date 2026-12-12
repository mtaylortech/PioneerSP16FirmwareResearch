# tools/upd — build and check custom SP-16 1.60 `.UPD` packages

These are the research project's own packaging tools, ported so they run from a
plain checkout. They contain **no firmware and no key**. You supply both, and
everything you build stays on your machine.

The format, limits and test gates behind these tools are explained in
[docs/upd-agent-guide/](../../docs/upd-agent-guide/README.md). For a short
human walkthrough, start with
[QUICKSTART.md](../../docs/upd-agent-guide/QUICKSTART.md).

> A package that builds, passes these checks and is accepted by the device's own
> checker is **not** shown to be safe on hardware. No custom `.UPD` has been
> installed on a physical unit in this project's records. Read
> [RECOVERY.md](../../docs/upd-agent-guide/RECOVERY.md) before going anywhere
> near a real SP-16.

## What is here

| File | What it does | Needs |
|---|---|---|
| `sp16base.py` | Where your inputs live (`$SP16_BASE`) and the SHA-256 pins every tool checks | stdlib |
| `prepare_base.py` | Checks your `.UPD` and key file, decrypts the ISO, extracts the files the tools need | `cryptography`, `pycdlib` |
| `build_candidate.py` | Builds a candidate `.UPD`: stock ISO metadata, conservative layout, your `pdj.tar.gz` changes, boot-limit guard, deterministic output plus a manifest | `cryptography`, `pycdlib` |
| `upd_crypto.py` | Per-sector AES-256-CBC container encrypt/decrypt and trailer | `cryptography` |
| `upd_trailer.py` | Reads a trailer and predicts the device checker's verdict; makes deliberately broken copies for negative tests | stdlib |
| `pdj_tar.py` | Rewrites `pdj.tar.gz` without extracting it, so ownership and modes are kept; member-level diff | stdlib (+ `gzip` for `diff`) |
| `pdj_strict.py` | Strict archive parser that follows the device's BusyBox 1.20.2 `tar` rules | stdlib |
| `payload_envelope.py` | The two boot limits: compressed size ≤ 4,561,658 B and the estimated 128 MiB tmpfs peak | stdlib + your rootfs archives |
| `iso_diff.py` | Compares a candidate's ISO with the stock ISO entry by entry against the layout | `cryptography`, `pycdlib` |
| `gate_a.sh` | Gate A: runs the device's own `check_sig` under `qemu-arm` on Linux | `qemu-user`, prepared sysroot |
| `apply_app_patch.py` | Applies or reverts a hash-pinned byte patch (`patches/*.json`) to your own copy of a firmware file | stdlib |
| `patches/h22-longpress-300ms.json` | Example app patch: long-press 500 → 300 ms (Gates A–C passed in emulation) | — |
| `examples/startup-hook/` | Worked example: a persistent startup hook (one line added to `pdj/apl_start`) | stdlib |
| `autoexec/` | Build an `autoexec.bin` for the stock USB-stick autoexec path: runs your code on a running unit **without flashing** ([autoexec/README.md](autoexec/README.md)) | `cryptography`, dosfstools, mtools |
| `tests/selftest.py` | Firmware-free tests of the algorithms and refusals | `cryptography` |

Not ported (still private research code): Gate B (the original installer run
against simulated flash) and the Gate C boot harnesses. See
[Gates B and C](#gates-b-and-c-not-published-yet).

## Setup

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install cryptography pycdlib
python3 -I tools/upd/tests/selftest.py          # no firmware needed; expect OK
```

Make a private folder **outside any git repository** and put two files in it:

```text
sp16-base/inputs/TORAIZSP16_ver160.UPD   # official 1.60 download (docs/firmware-reference.md)
sp16-base/inputs/aes256.key              # from Pioneer's SP-16 GPL source release (tools/decode/README.md)
```

| Input | Bytes | SHA-256 |
|---|---:|---|
| `TORAIZSP16_ver160.UPD` | 99,495,956 | `ff1cc60c4b6e2a3793196486826e78eb223e2f86cd95b5c968f6fca3ade537a4` |
| `aes256.key` (the file as shipped) | 90 | not published, see below |

No hash of the key file is published ([CONTRIBUTING.md](../../CONTRIBUTING.md)).
The tools check it a different way: it must decrypt the pinned `.UPD`'s ISO
volume descriptor (bytes `0x8000`–`0x87ff`) to known content, whose SHA-256
`be86535f…41eb` is in `sp16base.py`. A wrong key file cannot pass. Only the
bytes before the first newline or NUL, at most 31 of them, are used as the key
([FORMAT.md §3](../../docs/upd-agent-guide/FORMAT.md#3-encryption)).

```sh
export SP16_BASE=$PWD/sp16-base
python3 -I tools/upd/prepare_base.py --sysroot   # --sysroot only if you will run Gate A
```

`prepare_base.py` refuses any input or output whose hash is not the pinned
value.

## Reproduce the reference no-op build first

Before you change anything, build a package with stock application content and
compare its hash. This proves your inputs and toolchain match the research.

```sh
python3 -I tools/upd/build_candidate.py --out builds/noop/candidate.UPD --gzip zlib
```

| Build | `.UPD` bytes | `.UPD` SHA-256 | `pdj.tar.gz` SHA-256 |
|---|---:|---|---|
| no-op, `--gzip zlib` | 19,636,244 | `0f5838eba004b9f00b55ae651ff12b402a83ba710ae915708cd0dad995a95b4c` | `e67d308712713997ae22d0c5c86ec47b2235c06a711bccdb2484d5f0e0e8403c` (4,558,783 B) |
| no-op, `--gzip gnu` | 19,640,340 | `1fc588dfcc78e6ed10fe90f3ed0327804af4bfcfbfc4d9ba2424fa1d182bc082` | `c529afb5…ee3` = stock (4,561,658 B, zero headroom) |
| `patches/h22-longpress-300ms.json` applied, `--gzip zlib` | 19,636,244 | `dde492319a3d04dbdfc4db040a3495bf05acefcc1c98b16059cea4060459782e` | `cd883b02171eb32451c2d21e314a8a0ad60adafe64a2048daa55a9c5809ca023` |

**How these were checked:** the research recorded the no-op and H22 hashes on
macOS (Python 3.10.1, pycdlib 1.22.0, research copy of the builder). On
2026-12-12 this public port reproduced all three byte for byte on Linux arm64
with Python 3.10.12, zlib 1.2.11, cryptography 51.0.1, pycdlib 1.23.0 and GNU
gzip 1.10. Two consecutive no-op builds were identical.

If your zlib build gives a different deflate stream, the `.UPD` hash will
differ even though the content is the same. In that case, check with
`iso_diff.py` and `pdj_tar.py diff` (below) that only the compression
differs. Record your versions: the builder writes them into
`<out>.manifest.json` under `toolchain`.

## Build a change and inspect it

```sh
# replace / add members of pdj.tar.gz (names must start with pdj/)
python3 -I tools/upd/build_candidate.py --out builds/feat-01/candidate.UPD --gzip zlib \
    --pdj-replace pdj/apl_start=my/apl_start --pdj-add pdj/my_tool.sh=my/my_tool.sh:0755

python3 -I tools/upd/iso_diff.py builds/feat-01/candidate.UPD \
    --layout builds/feat-01/candidate.UPD.manifest.json --extract-pdj builds/feat-01/packed.tar.gz
python3 -I tools/upd/pdj_tar.py diff "$SP16_BASE/extracted/images/pdj.tar.gz" builds/feat-01/packed.tar.gz
python3 -I tools/upd/payload_envelope.py builds/feat-01/packed.tar.gz
python3 -I tools/upd/upd_trailer.py verify builds/feat-01/candidate.UPD
```

- `iso_diff.py` must print `RESULT: PASS`.
- `pdj_tar.py diff` exits 1 whenever members differ, which is expected for a
  change. Check that the listed differences are exactly the ones you
  intended.
- The builder refuses (exit 2) a payload that is over either boot limit or
  outside the strict archive rules. It also refuses (exit 3) to overwrite an
  earlier output. There is no bypass.
- `--version` changes only the 5-byte trailer text, not anything the unit
  installs.

Full option list: [WORKFLOW.md §4](../../docs/upd-agent-guide/WORKFLOW.md#4-build-one-intended-payload-change).
Archive rules: [PAYLOAD.md](../../docs/upd-agent-guide/PAYLOAD.md).

### Example 1: app patch (no Pioneer bytes shared)

```sh
mkdir -p private && tar -xzf "$SP16_BASE/extracted/images/pdj.tar.gz" -C private pdj/EP085_Main_R
python3 -I tools/upd/apply_app_patch.py apply tools/upd/patches/h22-longpress-300ms.json \
    private/pdj/EP085_Main_R private/EP085_Main_R.h22
python3 -I tools/upd/build_candidate.py --out builds/h22/candidate.UPD --gzip zlib \
    --pdj-replace pdj/EP085_Main_R=private/EP085_Main_R.h22
```

Keep `private/` out of git: it holds Pioneer's application. The patch tool
refuses any input whose hash is not the pinned stock (or patched) file, and it
checks the old bytes at every address. `revert` restores the stock bytes
exactly. On 2026-12-12 `apply` changed exactly one byte (file offset
0x3135a8, 0x7d → 0x4b), and `revert` gave back the stock file.

### Example 2: startup hook

See [`examples/startup-hook/make_hook_inputs.py`](examples/startup-hook/make_hook_inputs.py).
It inserts one guarded, backgrounded line after the eMMC mount in your own
`pdj/apl_start` and writes a demo payload:

| Output (nonce `demo`) | SHA-256 |
|---|---|
| hooked `apl_start` (11,665 B) | `11fe81b7ea7b728245333a48658b87cc5e40efbec13a9eb7af44f9234206a031` |
| `hook_payload.sh` (328 B) | `64bddd4601fa933e1a7ace4ee73bc0f09cffcaf394f6e619dd66abd4876246a3` |
| `pdj.tar.gz` (4,559,072 B, 2,586 B headroom) | `2aea3470ffb4e54b1227cd75b9589493ee5c24d3ccddc5c0c912dcacfdb4f798` |
| `.UPD` (19,638,292 B) | `f6d2a0028f6bf9ca915f7c1e578e35c463d0ebdc7914367b8f334b92fca2ecd5` |

Test status: the same hook construction (anchor line, guard, background, console
output) passed Gates A–C in emulation as research experiment H11 (HF-F54–F57).
This exact build is different: its file name and marker text changed, so it
has **not** been run through Gates A–C. These hashes come from building it, not
from testing it.

## Gate A (device checker) on Linux

```sh
sudo apt install qemu-user        # provides qemu-arm / qemu-arm-static
tools/upd/gate_a.sh builds/feat-01/candidate.UPD      # expect: VERDICT: ACCEPT, exit 0
python3 -I tools/upd/upd_trailer.py xor builds/feat-01/candidate.UPD -o /tmp/bad.UPD --offset 100 --value 1
tools/upd/gate_a.sh /tmp/bad.UPD                      # expect: VERDICT: REJECT(255), exit 255
```

`gate_a.sh` was tested on 2026-12-12 with the pinned `check_sig` under QEMU
8.2.2 on synthetic packages: accept, stale CRC (REJECT 255), missing marker
(REJECT 1), changed bytes outside the 4 compared marker bytes (ACCEPT), missing
file (ERROR 255:io), wrong checker hash (refused, exit 2) and missing libc
(HARNESS-ERROR). Device acceptance of the reference candidates themselves is a
research result (HF-F13, HF-F75), not repeated by this port.

## Gates B and C (not published yet)

Gate B runs the device's original installer against simulated flash and checks
what it writes. Gate C boots what Gate B wrote on an emulated board and observes
the feature. Both are needed before a candidate counts as handoff-ready
([VALIDATION.md](../../docs/upd-agent-guide/VALIDATION.md)). Both still live in
the private research workspace. They depend on a host-specific VM, an
`LD_PRELOAD` shim, storage stand-ins and per-feature scorers.
[PUBLISHING.md](../../docs/upd-agent-guide/PUBLISHING.md#tooling-worth-extracting-in-a-later-code-contribution)
lists what porting them would take. Until then, the gates a researcher can run
from this repository are the build checks and Gate A.

## Licence and contents

These tools are MIT (repository [NOTICE.md](../../NOTICE.md)). A patch file's
`old` byte values are the few stock bytes needed to check that the patch
applies. They are included only for that purpose and are not covered by the
project's licence.
