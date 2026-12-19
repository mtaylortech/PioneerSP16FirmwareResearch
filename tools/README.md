# tools/

All code here is MIT-licensed project work. **No firmware and no key are
included.** Scripts marked "original" are published unchanged (apart from a
provenance header) and depend on the original research folder layout; they
are here so you can see exactly how results were produced.

| Path | What | Runs standalone? |
|---|---|---|
| `decode/upd_decrypt.py` | Decrypt a `.UPD` to its ISO. See `decode/README.md`. | **Yes** (any OS, `cryptography`) |
| `decode/decode.py` | Original full decoder/extractor/auditor. | No — macOS + research layout |
| `upd/` | Build and check custom 1.60 `.UPD` packages: base preparation, deterministic builder with boot-limit guard, strict archive parser, ISO diff, Gate A runner, hash-pinned app-patch tool, startup-hook example, `autoexec/` (no-flash USB-stick `autoexec.bin` builder), firmware-free self-tests. See `upd/README.md`. | **Yes** (`cryptography`, `pycdlib`; Gate A needs Linux + `qemu-user`), with your own 1.60 `.UPD` and GPL-release key file |
| `netdbg/` | USB-stick `autoexec.bin` that gives root SSH over the LINK port of a running unit, RAM only (shown on a physical 1.60 unit); builder that requires your own public key; Mac helpers (SSH config, panel/touch-strip recorder); Pro DJ Link listener, fake CDJ and read-only sync-state reader; firmware-free tests. See `netdbg/README.md`. | **Yes** (as for `upd/autoexec/`), with your own 1.60 `.UPD`, the GPL-release key file and an SSH key; using it needs a unit and an Ethernet cable |
| `ramwrite/` | Guarded writes to the running application's memory over netdbg: set the tempo through the ClockManager pending cell, patch one aligned code word (check, apply, revert); fake-`/proc` tests. Shown on a physical 1.60 unit; see `../docs/ramwrite.md`. | **Yes** (Python 3 for the tests); using it needs a unit running netdbg |
| `screen/` | Grab the unit's screen (`/dev/fb0`, 800×480 RGB565) as PNG over netdbg, read-only, no imaging library; tests. See `screen/README.md` and `../docs/screen-capture.md`. | **Yes** (Python 3 for the tests); grabbing needs a unit running netdbg |
| `inject/` | Synthetic panel input for a running 1.60 unit: a guarded one-word hook plus a trampoline in RAM (unit-side agent with auto-revert), a Python API and CLI to press buttons, turn encoders, hit pads, move knobs and tap the touchscreen, and a sequence runner; fake-`/proc` tests. Shown on a physical 1.60 unit; see `inject/README.md` and `../docs/input-injection.md`. | **Yes** (Python 3 for the tests; `clang` to re-assemble the trampoline); using it needs a unit running netdbg |
| `midi/` | MIDI clock/transport test tools: a macOS CoreMIDI sender/logger (ctypes) and a read-only tempo watcher for the unit. See `midi/README.md` and `../docs/sequencer/locks-and-midi-clock.md`. | **Yes** (macOS Python 3); the watcher needs a unit running netdbg |
| `henryford/` | Henry Ford crash collector and boot chooser: USB-stick payload (chooser screen, crash collector, stack-scan backtrace helper), the one-line `apl_start` startup hook and its loader, and the VM test suite. Shown on a physical 1.60 unit (2026-12-18). See `henryford/README.md`. | Partly: needs the Freescale GCC 4.6.2 toolchain to build, and your own 1.60 `.UPD` to make a stick or loader package |
| `firmware/corpus.py` | Original six-release catalog query/build tool. | No — needs unpublished local inventories |
| `firmware/extract.py` | Original hardened per-release extraction entry point. | No — research layout |
| `firmware/ghidra/*.java` | Ghidra scripts for the 1.30→1.31 function-correspondence pilot. | In Ghidra, with your own 1.30/1.31 binaries |
| `ghidra/*.java` | Ghidra scripts from the 1.60 startup / Send-widget static analysis. | In Ghidra, with your own 1.60 binary |
| `contracts/slice_contracts.py`, `trace_records.py` | ARM32 partial-layout contract checker and trace-record helper (methodology). | Yes (stdlib), with your own trace data |
| `normalization/` | Host-side WAV peak normalizer, independent oracle, 278-check synthetic fixture suite. See `normalization/README.md`. | **Yes** (Python stdlib) |
| `fx/` | Pure-Python models of every reconstructed 1.60 effect, the `EffectBase` wrapper, the FX processors, the mixer, buses, output stage and headphone router, bit-exact to the 1.60 routines run in a single-function emulator; ports of the glibc 2.13 maths they need (`glibc_expf.py` is LGPL-2.1-or-later, the rest MIT). See `fx/README.md` (model index and quickstart); the emulation harness that validated them is in `fx/verify/` (reference code). | **Yes** (Python stdlib). Checking against firmware needs your own 1.60 files |
| `seq/` | Pure-Python models of the 1.60 sequencer: the per-block clock and play head, step time with nudge and swing, tempo inputs, the `StepData` record and its lock words, lock and trigger-type consumers, scene/pattern switching and arrangement advance, and one sample-track voice from trigger to output; all but `lock_persist.py` matched the 1.60 code run in a unicorn emulator. See `seq/README.md` (model index and quickstart); the emulation harness that validated them is in `seq/verify/` (reference code). | **Yes** (Python stdlib), except `voice_trigger.py`'s tables and the FX-lock paths, which need inputs read from your own 1.60 file; `seq/verify/` needs your own 1.60 files |
| `player/` | Pure-Python models of the 1.60 sample player, bit-exact to the 1.60 routines run in emulation: the TIME STRETCH OFF engine (`TimeStretchScratch`: position law, 2× half-band grid, cubic, pitch-down gain and tone sections) and the pitch-ratio law, as a simple fresh-voice model and as a persistent per-track model (flush-to-zero, carried state, ratio-1 snap, reverse) that also covers RESMPL; and the M.TMP engine (`TimeStretchFGPR`: splice stretcher, anti-alias filter, linear resampler) from voice start. Check scripts reuse the `seq/verify/` rig; some paths are not covered (see `player/README.md`). See `player/README.md` and `../docs/sample-player/README.md`. Laws reviewed by the worker/critic loop (2026-12-16). | **Yes** (Python 3 + numpy), with constants read from your own 1.60 file; the check needs your own 1.60 files as `seq/verify/` does |

Labels and the import script for Ghidra are in `../symbols/`.

## Not included, and why

- **The QEMU / Qiling / Unicorn emulation harness.** It was built around
  copies of the firmware root filesystem, patched third-party tool trees
  (QEMU 10.0.14, GLib, XQuartz) and many one-off launchers with hardcoded
  paths. Publishing it would mean publishing firmware-derived disk images and
  large third-party trees. `docs/findings.md` describes what it achieved and
  how, so it can be rebuilt; this is listed as a gap in `docs/open-questions.md`.
- **The macOS Normalize preview/Keep prototype and the firmware-side
  reader/cache fixtures.** They depend on original ARM code bytes or the
  emulation harness. Their results are written up in `docs/findings.md`.
