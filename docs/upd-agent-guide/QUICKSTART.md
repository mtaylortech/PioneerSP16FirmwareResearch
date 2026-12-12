# Quickstart: build your own 1.60 `.UPD`, for people

This is the short human path through the guide. The other pages are written
so an AI agent can follow them strictly, with every claim tied to a finding.
This page links to them rather than repeating them.

**Status of the whole approach:** packages built this way pass the device's
own checker and installer and boot their change **in emulation**. None has
been installed on a real SP-16 in this project's records. You take the risk
for your own unit.

## 1. Get the two inputs (you, not this repo)

- The official **1.60** update `TORAIZSP16.UPD` from AlphaTheta's support site
  ([firmware-reference.md](../firmware-reference.md)), SHA-256 `ff1cc60c…537a4`.
- The key file `aes256.key` from Pioneer's SP-16 **GPL source release**
  ([tools/decode/README.md](../../tools/decode/README.md)), 90 bytes. No hash of it is
  published; `prepare_base.py` checks it by decrypting a known part of the official package.

Put both in a private folder outside any git repository, under `inputs/`.
Never commit or share them, the ISO you decrypt, or packages you build.

## 2. Install and self-test

```sh
python3 -m venv .venv && . .venv/bin/activate && pip install cryptography pycdlib
python3 -I tools/upd/tests/selftest.py                # no firmware needed
export SP16_BASE=/path/to/your/private/sp16-base
python3 -I tools/upd/prepare_base.py --sysroot        # checks hashes, decrypts, extracts what the tools need
```

## 3. Prove your setup matches the research

```sh
python3 -I tools/upd/build_candidate.py --out builds/noop/candidate.UPD --gzip zlib
sha256sum builds/noop/candidate.UPD    # expect 0f5838eb…595b4c (full value in tools/upd/README.md)
```

If the hash differs, see
[tools/upd/README.md](../../tools/upd/README.md#reproduce-the-reference-no-op-build-first).

## 4. Make one small change

Only the application archive `images/pdj.tar.gz` is changed. The bootloader,
root filesystem and panel firmware are left out of the package entirely
([FORMAT.md §5](FORMAT.md#5-conservative-package-layout)). Two worked examples:

- **App patch:** `tools/upd/apply_app_patch.py` with
  `tools/upd/patches/h22-longpress-300ms.json`, then
  `build_candidate.py --pdj-replace pdj/EP085_Main_R=…`.
- **Startup hook:** `tools/upd/examples/startup-hook/make_hook_inputs.py`, then
  `build_candidate.py --pdj-replace pdj/apl_start=… --pdj-add …:0755`.

The builder refuses anything that would break the boot. The tightest limit:
the compressed archive must stay ≤ 4,561,658 bytes, which leaves about 2.9 KB
over stock ([PAYLOAD.md](PAYLOAD.md), [NATIVE-CODE.md](NATIVE-CODE.md)).

## 5. Check what you built

`iso_diff.py` (must PASS), `pdj_tar.py diff` (only your intended members),
`upd_trailer.py verify`, and on Linux `gate_a.sh`. That runs the device's own
checker and must print `VERDICT: ACCEPT`. Commands are in
[tools/upd/README.md](../../tools/upd/README.md#build-a-change-and-inspect-it).

Gate A shows only that the checker accepts the file. The research also ran the
original installer against simulated flash (Gate B) and booted the result
(Gate C). Those harnesses are not published yet. Until they are, a package
built from this repository has had **less** testing than the research
candidates ([VALIDATION.md](VALIDATION.md)).

## 6. Before any real unit

If you only want to run your own code on a unit, you don't need a `.UPD` at all.
The stock USB-stick autoexec route runs it from a stick without flashing
([AUTOEXEC.md](AUTOEXEC.md), tools in `tools/upd/autoexec/`).


Read [RECOVERY.md](RECOVERY.md) (what can go wrong, and the way back) and
[HARDWARE-TESTING.md](HARDWARE-TESTING.md) (a step-by-step ladder, starting
with the official update and the no-op build). The update itself uses the
vendor procedure: FAT32 stick, file named `TORAIZSP16.UPD` in the root, hold
**MODE + HOLD** at power-on, insert the stick when asked.

Please report what happens, good or bad, with the *Hardware test report* issue
template.

## Where to go next

| You want to… | Read |
|---|---|
| Understand the container and encryption | [FORMAT.md](FORMAT.md) |
| Know what the device accepts in `pdj.tar.gz` | [PAYLOAD.md](PAYLOAD.md) |
| Know what code can run on the unit | [NATIVE-CODE.md](NATIVE-CODE.md) |
| See what counts as "tested" | [VALIDATION.md](VALIDATION.md) |
| Check where a claim comes from | [EVIDENCE.md](EVIDENCE.md) |
