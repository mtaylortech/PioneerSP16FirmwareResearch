# tools/seq/verify — sequencer emulation harness (REFERENCE CODE)

The scripts that produced the "matched the 1.60 code" results in
[`../../../docs/sequencer/`](../../../docs/sequencer/README.md): unicorn emulation of the original 1.60 routines (single
functions up to the real ClockManager → PlayHeadManager → Sequencer → dispatcher → receiver chain), compared event by
event and byte by byte with the models in [`../`](../README.md). MIT, like the rest of `tools/seq/`.

They contain **no firmware bytes**. Every script reads your own copy of the 1.60 application and checks its SHA-256
(`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, 12,000,396 bytes, image base `0x8000`) before
it does anything. Obtain and decode 1.60 yourself (see [tools/decode/](../../decode/)); never commit the result.

Published from the research workspace with **minimal edits** (import paths and file locations only; see
[Edits made for publication](#edits-made-for-publication)). The library
modules `lib/darwin_ctr_fix.py` and `lib/armflow.py` are identical to the copies in
[`tools/fx/verify/lib/`](../../fx/verify/README.md); `lib/emu.py` and `lib/sp16img.py` differ from those only by the
environment variables below.

## Requirements

- Python 3 with `pip install -r tools/seq/verify/requirements.txt` (`capstone`, `unicorn`, `lief`, `pyelftools`).
  The research runs used unicorn 2.1.4. On macOS inside a restricted sandbox, `lib/darwin_ctr_fix.py` works around a
  host trap at unicorn start-up (see its docstring); on Linux it does nothing.
- Your own 1.60 files:

| Variable | What to point it at | If unset |
|---|---|---|
| `SP16_APP` | your own 1.60 application `EP085_Main_R` (SHA-256 above) | `tools/seq/target/EP085_Main_R_fw160` |
| `SP16_LIBDIR` | a folder with `libm.so.6` and `libgcc_s.so.1` from the root filesystem of the same 1.60 release | `tools/seq/decoded/lib/` |
| `SP16_APP150_ELF` | your own **1.50** application ELF (only `H007_stepdata_layout.py`; SHA-256 checked by `lib/xver.py`) | `tools/seq/target/app-1.50.elf`; the script stops with `FileNotFoundError` if it is missing |

`tools/seq/target/`, `tools/seq/decoded/` and `tools/seq/verify/out/` are git-ignored by the repository root `.gitignore`.
**Never commit them.**

## Running

From the repository root:

```sh
export SP16_APP=/path/to/your/EP085_Main_R SP16_LIBDIR=/path/to/your/1.60/lib
python3 -B tools/seq/verify/H003_step_time.py --out /tmp/seq-h003 --jobs 4
```

The scripts find `lib/` and the models in `tools/seq/` by their own location; no `PYTHONPATH` is needed. Each prints
its sections, `PASS`/`FAIL` lines, the SHA-256 of its JSON report and ends `RESULT: 0 failed checks` on success.

- **Always pass `--out` to a folder outside the repository.** The output is firmware-derived: `report.json` and
  `log.txt` quote instruction mnemonics and operands of firmware functions, `H001` writes `ctor_dump.txt`, and
  `H008` / `H009` / `H012` cache a full word-by-word disassembly of `.text` as a pickle under `<out>/cache/`. That
  output must never be committed. The default (`verify/out/…`) is git-ignored, but do not rely on it.
- Usage strings and docstrings still read `.venv/bin/python harness/H0xx_….py --out harness/out/H0xx`, and refer to
  `models/<name>.py`; read them as `python3 tools/seq/verify/H0xx_….py` and `tools/seq/<name>.py`.
- Docstrings mention research cycle logs (`kb/cycles/…`) and output folders of the research workspace. Those are not
  published; the conclusions are in the docs and the
  [findings ledger](../../../research-notes/S-sequencer/findings-ledger.md).
- Scripts import each other: `H004` → `H003`; `H005` → `H003`, `H004`; `H006_tempo` → `H003`, `H004`; `H006_scene_bpm`
  → `H006_tempo`; `H009` → `H003`, `H008`; `H010` → `H003`, `H005`; `H011` → `H003`; `H012` → `H003`, `H011`. Keep the
  folder together.

## What each script tests

| Script | Checks (static = instruction assertions on the file; E = emulation) | Models | Findings |
|---|---|---|---|
| `H001_sequencer_object.py` | Sequencer RTTI and 9 vtables, size 0x1890, ctor, block-timing fields, play state, transport flags | — | S-F001–S-F006 |
| `H002_block_loop.py` | Real ClockManager / Nudger / clock generators / PlayHeadManager per block vs the clock model; head law; step window tests; order inside processBlock | `seq_clock` | S-F007–S-F011 |
| `H003_step_time.py` | `stepTime` 0x19401c direct calls; real chain CM → PHM → Sequencer, every dispatch; length source; offset clamp edges (`--only s1,e1,e2,e3,e4`, `--jobs N`) | `seq_steps` | S-F012–S-F016 |
| `H004_swing.py` | Swing object and `swingRate` owner path, setter clamp, swing in processBlock, swung retrigger repeats | `seq_steps` | S-F017–S-F020 |
| `H005_nudge_track_timing.py` | Lock 10 and the track default nudge, nudge × window law, per-track timing census, mid-play nudge changes | `seq_steps` | S-F021–S-F025 |
| `H006_tempo.py` | `projectBpm` storage, tempo setter + pending cell, tap / encoder / Nudger, mid-play tempo changes, what the Sequencer and FX see | `seq_clock`, `seq_steps`, `seq_tempo` | S-F026–S-F030 |
| `H006_scene_bpm.py` | Scene BPM → SectionSequencer → ClockManager route (126 cases) | `seq_clock` | S-F031 |
| `H007_stepdata_layout.py` | StepData size and header, `checkValidity`, the five lock accessor families (68,143 real calls), 1.50 → 1.60 masked comparison, step matrix (**needs the 1.50 ELF too**; `--quick` for a shorter run) | `stepdata` | S-F032–S-F035 |
| `H008_paramlocks.py` | ParamIndex meaning per track type; dispatcher → receivers; PPM apply → PlayerUnit setters (`--n1`, `--n2`, `--seed`) | `stepdata`, `paramlocks` | S-F036–S-F040 |
| `H009_trigger_types.py` | Trigger-type consumers (taint + scans), producers, per-type behaviour at every receiver, `processStep` (`--n1..--n3`, `--seed`) | `stepdata`, `paramlocks`, `trigtypes` | S-F041–S-F043 |
| `H010_pattern_scene.py` | Scene/pattern containers, switcher + Synchronizer quantise, head reset and double step 0, arrangement advance (`--skip S123`, `--jobs N`) | `pattern_switch`, `seq_steps` | S-F044–S-F048 |
| `H011_voice_trigger.py` | PPM latch → PlayerUnit render → Amplifier, onset law, several triggers per block, idle early return, end to end from processBlock | `voice_trigger`, `seq_steps` | S-F049–S-F051 |
| `H012_lock_persist.py` | Locks after the trigger: apply / persist / revert per family (E1–E6) — **hypothesis S-H012, in progress, not a confirmed finding** (`--n1`, `--seed`, `--skip e1,e2a,…`) | `lock_persist`, `trigtypes`, `paramlocks`, `stepdata`, `voice_trigger` | — (S-H012) |
| `lib/emu.py`, `lib/standins.py` | single-function unicorn emulator (explicit loader, real 1.60 libm/libgcc, Python stubs for heap/mem functions, traps on everything else); shared stand-in objects | | |
| `lib/sp16img.py`, `lib/armsweep.py`, `lib/armflow.py`, `lib/rtti.py`, `lib/thiscensus.py`, `lib/xver.py` | static helpers: image reader and direct-call scan, word-by-word ARM sweep, value-tag flow, RTTI/vtable scanner, `this`-field census, 1.50 ↔ 1.60 masked comparison | | |
| `lib/trackrig.py`, `lib/darwin_ctr_fix.py` | real TrackUnit::processBlock rig (from the effects harness); macOS host shim | | |

## Re-run in this layout

Every script was re-run from this folder layout on 2026-12-02 (Linux aarch64, 4 cores, Python 3.10, unicorn 2.1.4,
capstone 5.0.7, lief 1.0.0), with `SP16_APP` / `SP16_LIBDIR` pointing at the research copies of the 1.60 files. Where
the run was complete, the report SHA-256 equals the one recorded in the research workspace for that script.

| Script | Result | Time | Report SHA-256 (same as the research run) |
|---|---|---|---|
| `H001_sequencer_object.py` | 0 failed checks | 4 s | `fdb3f23b…3941` ✓ |
| `H002_block_loop.py` | 0 failed checks | 56 s | `3333c0eb…dafb` ✓ |
| `H003_step_time.py --jobs 4` | 0 failed checks | 81 s | `5ecacbba…fb95` ✓ |
| `H004_swing.py --jobs 4` | 0 failed checks | 55 s | `9ca8df84…b508` ✓ |
| `H005_nudge_track_timing.py --jobs 4` | 0 failed checks | 71 s | `48265bcb…4ef1` ✓ |
| `H006_tempo.py --jobs 4` | 0 failed checks | 93 s | `8c4efd8e…e256` ✓ |
| `H006_scene_bpm.py` | 0 failed checks | 3 s | `4697ec31…c1c1` ✓ |
| `H007_stepdata_layout.py` | **not run**: no 1.50 ELF on the test machine (stops with `FileNotFoundError` as described above) | — | — |
| `H008_paramlocks.py` | 0 failed checks | 15 s | `e06f5ca4…5445` ✓ |
| `H009_trigger_types.py` | 0 failed checks | 88 s | `4352191d…886b` ✓ |
| `H010_pattern_scene.py --skip 13` | static section and E2 (arrangement): 0 failed checks. **E1 and E3 not re-run** here: E1 alone takes longer than the 3-minute limit of the test shell | 29 s | partial run, not comparable |
| `H011_voice_trigger.py` | 0 failed checks | 75 s | `3ccba644…c0b4` ✓ |
| `H012_lock_persist.py` | 0 failed checks | 41 s | `58bfbf6a…8cd2` ✓ (research round 2) |

## Edits made for publication

Nothing else in the scripts was changed.

| File | Edit |
|---|---|
| `H002`…`H012` (12 scripts) | `sys.path.insert(0, os.path.join(HERE, "models"))` → `sys.path.insert(0, os.path.dirname(HERE))`: the models are in `tools/seq/`, not in `harness/models/` |
| `H002_block_loop.py` | one comment: a private folder name replaced by "the effects harness tools/fx/verify/H049_*" |
| `lib/emu.py` | `TARGET` reads `$SP16_APP`, `LIBDIR` reads `$SP16_LIBDIR` (fallbacks: the research-layout paths) |
| `lib/sp16img.py` | `TARGET` reads `$SP16_APP` |
| `lib/xver.py` | `T160` reads `$SP16_APP`; `T150` (a private absolute path) now reads `$SP16_APP150_ELF`; docstring provenance reworded |
| `lib/rtti.py`, `lib/trackrig.py` | docstring provenance: private paths replaced by the published `tools/fx/verify/` file names |

Not published: the SHA-256 of the 1.60 `libm.so.6` / `libgcc_s.so.1` (the emulator prints what it loads).
