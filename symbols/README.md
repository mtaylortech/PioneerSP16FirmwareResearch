# symbols/ — analyst labels and disassembly for EP085_Main_R (firmware 1.60)

Everything here applies to **one exact binary**:

| Field | Value |
|---|---|
| File | `EP085_Main_R` (main sampler application, from `pdj.tar.gz` in the update) |
| Firmware | 1.60 (app `Rev.6550`) |
| Size | 12,000,396 bytes |
| SHA-256 | `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464` |
| Ghidra language / base | `ARM:LE:32:v8`, image base `0x8000`, ARM (not Thumb) for the listed routines |

**Addresses are wrong for every other firmware version.** Version 1.50's
application (`075cff7a…`) differs; do not apply these labels to it.

## Files

| File | What it is |
|---|---|
| `labels-1.60.json` | 136 labels (75 functions/labels + 61 resolved imports), with priority, rationale, alternate names seen in earlier passes, and the research file each came from. |
| `labels-1.60.csv` | Same, as CSV. |
| `classes-rtti-1.60.csv` | All 1,665 classes with RTTI names in the 1.60 binary (enum typeinfos left out): class name, vtable address point (blank if the class has no vtable of its own) and typeinfo address. Every vtable was checked to have the typeinfo at vt−4 and 0 at vt−8. Extracted from the binary's typeinfo records; names are the compiler's, not inferred. See [docs/subsystems/](../docs/subsystems/README.md). |
| `labels-1.60.ImportSymbolsScript.txt` | `name address` lines for Ghidra's stock `ImportSymbolsScript.py` (imports omitted). |
| `annotations-reviewed-1.60.json` | 26 reviewed annotation entries (22 distinct addresses; some addresses were annotated twice) with written rationale. These are the priority-1 labels. |
| `partial-structures-1.60.txt` | Partial analyst views of `LiveSamplerApplication`, `MessageManager`, `MessageQueue` and others. Unknown offsets are left undefined. |
| `SP16ImportLabels.java` | Ghidra script (plain Java, no Python setup): checks the program SHA-256, then applies the labels and rationale comments. Works in the GUI and headless. **Tested** 2026-11-11 with Ghidra 12.1.4. |
| `listings/` | 512 files for 256 functions: `<addr>.asm.txt` (disassembly) and `<addr>.inferred.c` (decompiler pseudocode), plus `index.json` with each file's provenance and hash. |

## How confident are these names?

- Every name is **inferred**. None is an original source name. The binary is
  stripped; names come from RTTI strings that survive in the binary (e.g.
  `LiveSamplerApplication`, `UIThread`, `MainWindow`, `ControllerDataManager`),
  diagnostic strings (e.g. `Settings::Settings()`), imported-library calls, and
  behaviour.
- **Priority 1** (22): reviewed annotations with a written rationale.
- **Priority 2**: names from the final refined export pass.
- **Priority 3**: names from parallel investigation rounds (UI paths, Send
  widget, input routes). Treat as working hypotheses.
- Names carry the address as a suffix (`sp16_initialise_00571d24`) so a wrong
  guess can be renamed without losing the anchor.
- `juce_*` names reflect that the app's message loop and window handling look
  like the JUCE C++ framework on X11. This is an interpretation from structure
  and call patterns, not a confirmed library identification.
- Function prototypes/signatures in the pseudocode are analyst conventions.

## How to use

1. Obtain firmware 1.60 yourself from the official source (see
   `docs/firmware-reference.md`) and extract `EP085_Main_R` with
   `tools/decode/`. Check its SHA-256 matches the table above.
2. In Ghidra: import it as ELF, language `ARM:LE:32:v8`, base `0x8000`, and
   run auto-analysis. The original project enabled ELF relocation modelling and
   disabled library loading; enabling relocation modelling avoids a wrong
   PLT/no-return inference that was hit early on.
3. Add this folder to Ghidra's script directories (Script Manager → Manage
   Script Directories), run `SP16ImportLabels.java` and select
   `labels-1.60.json`. Headless:
   ```sh
   analyzeHeadless <project_dir> <project_name> -import EP085_Main_R \
       -scriptPath /path/to/symbols \
       -postScript SP16ImportLabels.java /path/to/symbols/labels-1.60.json
   ```
   Alternatively, Ghidra's stock `ImportSymbolsScript.py` accepts the `.txt`
   file (names only, no comments; needs Ghidra's Python support).

**Tested result (2026-11-11, Ghidra 12.1.4, fresh import + full
auto-analysis):** all 75 non-import labels applied and verified at their
addresses, all 22 rationale comments present, 0 failures. Only 17 of the 75
addresses are function entries after stock auto-analysis; the other 58 are
applied as plain labels. The research created many of those functions by
hand. If you want them as functions, create a function at the label (Ghidra:
`F`) and the name carries over.

## About the listings — rights notice

The `listings/` files are machine output derived from Pioneer's copyrighted
program. They are published as research commentary and to support
interoperability study. **They are not covered by this repository's MIT or
CC BY 4.0 licenses.** You can regenerate them from your own copy of the
firmware with the steps above. See `../DISCLAIMER.md`.

## What is missing

- The native Ghidra project (with its types, comments and three partial
  structure types) is **not** included: native databases embed the firmware.
  Everything portable from it is in this folder.
- No labels yet for firmware 1.50, even though some research (Normalize reader
  cache, USB/updater) used 1.50. Those projects exist only as native databases
  in the original research; exporting their symbols is an open task.

---

## Class map (new): `classes-1.50.*` + `extract_architecture.py`

In addition to the hand-reviewed labels above, this folder now ships a
**machine-recovered class map** of the application, for **both 1.50 and 1.60**
(the 1.50 files are shown below; 1.60 files use the same layout with a `-1.60`
suffix). The class set is identical between the two releases — only addresses
differ:

- `classes-1.50.md` — 124 application classes grouped by subsystem, each with
  its vtable address, first virtual-method address, and counts. Human-readable.
- `classes-1.50.csv` — the same as a table.
- `classes-1.50.json` — the full machine-readable map, including every
  recovered **demangled method signature** per class and all virtual-method
  addresses.
- `extract_architecture.py` — the standalone, path-free regenerator.

**How it works.** `EP085_Main_R` is a stripped JUCE C++ program, but its
run-time type information (RTTI) survives: each polymorphic class leaves its
mangled `type_info` name in `.rodata`. The script demangles those names
(`c++filt`) and walks `type_info → vtable` to recover virtual-method entry
addresses, which were spot-checked against ARM function prologues. It reads the
binary **read-only** and emits only names and addresses — **no firmware bytes**.

**Regenerate (e.g. for 1.60 or another release):**

```
python3 extract_architecture.py /path/to/your/EP085_Main_R out_dir/
```

It parses the ELF program headers itself, so it is not hard-wired to one
release — but **every address it prints is specific to the binary you feed it.**
Do not reuse a 1.50 address on another version.

See [`../docs/architecture.md`](../docs/architecture.md) for the narrative map,
including the MIDI clock/sync path.

**Which binary is which (verified against `firmware/catalog.json`):**

| Release | `EP085_Main_R` size | SHA-256 (head) | mapped here |
|---|---|---|---|
| **1.50** | 11,993,612 | `075cff7a…` | yes — `classes-1.50.*` |
| **1.60** | 12,000,396 | `3d1392a6…` | yes — `classes-1.60.*` |

`labels-1.60.json` and the `listings/` describe the **1.60** binary
(`3d1392a6…`). The class map exists for both: `classes-1.50.*` for `075cff7a…`
and `classes-1.60.*` for `3d1392a6…`.

---

## FX function table: `fx-functions-1.60.csv`

A table of **1,072 addresses** in the **1.60** `EP085_Main_R` (`3d1392a6…`) that the
effects research named or identified: the FX processors and units, the `EffectBase`
interface and its slot-18 wrapper, the audio callback path from JUCE's ALSA thread,
every function of the twelve reconstructed effects and the shared oscillator, shared
DSP blocks, the mixer, buses, device output and headphone router, the parameter
managers, enum converters, SYNC and UI step routines, the Ducker trigger path, FX
vtables and typeinfos, and data tables. Six rows are offsets in other 1.60 files (see
`kind`). The narrative is in [`../docs/effects/`](../docs/effects/README.md).

The first version (386 rows) covered findings F005–F056. The second merge extended it to
every row of the research function table (findings F057–F213), with the rules below. An appendix pass (2026-12) added two
rows the generator had missed: `0x13880` (second address of a two-address cell) and `0x116a64`
(a row lost to the duplicate-address rule). See `research-notes/EDIT-LOG.md`.

| Column | Meaning |
|---|---|
| `address`, `end_address` | 1.60 virtual address; `end_address` only for code ranges |
| `name` | analyst name from the research notes (empty where the notes left it unnamed). `_sNN` = vtable slot NN. Some rows added in the second merge carry the research's short description instead of an identifier (for example `Volume slot 4 getIndex`). **Not** original source names |
| `kind` | `function`, `vtable`, `typeinfo`, `plt`, `data`, `code range`, `instruction`, `call site`; or `offset in libm.so.6` / `offset in libc.so.6` / `offset in uImage` for the six FPSCR rows that are **not** `EP085_Main_R` addresses (F202–F205) |
| `role` | what it does, in the research's words |
| `confidence` | `high` / `med` / `low` as recorded in the research (some rows split it, e.g. "high (vtable); role med") |
| `findings` | finding IDs in the [effects findings ledger](../research-notes/F-effects/findings-ledger.md) |

Notes:

- **1.60 only.** Facts carried from 1.50 work (the FX step-lock writers and table) are
  **not** in this table. They are labelled [1.50] in the ledger and
  [open-questions.md](../docs/open-questions.md#effects) (H003).
- **How the second merge was done** (generator and full report kept with the research
  packaging, not published). Rows from multi-address cells were split one address per
  row. Duplicate addresses inside the research table (193, mostly a function re-listed
  in a later section) were reduced to the latest row. Where a later row renamed one of
  the 386 first-version rows, the new name was applied only when both are identifiers
  (28 rows, for example `EffectBase_s22` → `EffectBase_setSkipClampEnable_s22`,
  `EffectBase_process_s18` → `EffectBase_dispatch_s18`, `FxProcessorBase_setFlag9d` →
  `FxProcessorBase_setFxOnOff_9d`, `*_processEntry_s25` → `*_process_s25`, `GainRamp_*` →
  `GainSmoother_*`). Where the later label is a description, the first-version name was
  kept and the label added to `role` (29 rows). 36 more rows got an updated role or
  confidence from a later finding. Bracketed [1.50] addresses were dropped.
- **One conflict, kept visible:** `0x6cb20` is named `static_init_phaser_sync_table`
  (F048) and is also the static initialiser of the headphone-source enum table
  `0xf62138` (F213). Both roles are in the row; it is *likely* one `.init_array`
  function that fills several tables.
- Cross-checked against this folder: all 26 FX class vtables that `classes-1.60.csv`
  lists agree with it, address and name (the other 39 vtable rows are classes the
  class map does not list). The addresses shared with `labels-1.60.*` are the
  imports `memcpy` and `tan` (same names), and two functions the label set names
  differently: `0x2c004c` (`ParameterBox_didChangeEncoderValue` here,
  `candidate_002c004c` there) and `0x5712cc` (audio-system config builder here,
  `sp16_build_mode_graph_005712cc` there). These are compatible readings; neither file
  was changed. Two differences from
  `classes-1.60.*`: the class map lists `CompositeFxUnit` with 8 virtual methods (its
  vtable has 52 slots under the end rule in the ledger, F009), and it files
  `CompositeFxUnit` and the two MultiModeFilter view controllers under
  "Sampling / Audio / DSP" rather than "Mixer / FX / Send / Routing". Neither file was
  changed.
- This table is not yet in the Ghidra import format of `labels-1.60.json`. To import
  it, convert the named `function` rows to that format, or to
  `ImportSymbolsScript.py`'s `name address` lines.

---

## Sequencer function table: `seq-functions-1.60.csv`

A table of **303 addresses** in the **1.60** `EP085_Main_R` (`3d1392a6…`) that the
sequencer research named or identified: the `Sequencer` object and its interfaces, the
`ClockManager`, `PlayHeadManager` and clock generators, the step-time, swing and nudge
code, the tempo setter and its inputs, the `StepData` accessors and lock-word families,
the trigger-type consumers, scene/pattern switching and arrangement advance, and the
sample-track player chain. Kinds: function 288, instruction 6, code range 4, data 2,
call site 1, vtable 1, typeinfo 1. The narrative is in
[`../docs/sequencer/`](../docs/sequencer/README.md).

Same columns as `fx-functions-1.60.csv` above (`address`, `end_address`, `name`, `kind`,
`role`, `confidence`, `findings`), sorted by address. The `findings` column cites
**sequencer** findings `S-F0xx` in the
[sequencer findings ledger](../research-notes/S-sequencer/findings-ledger.md). Names are
analyst names, **not** original source names.

Notes:

- **1.60 only.** Rows the sequencer research inherited from the effects research are not
  repeated here; they are in `fx-functions-1.60.csv`.
- **Overlaps.** No address is shared with `labels-1.60.*`. 20 addresses are shared with
  `fx-functions-1.60.csv` (6 with the same name, 14 different; among them the S-F033
  name correction `setAsIndex/getAsIndex` → `setOnlyIndex/getOnlyIndex` and the S-F044
  correction at `0x35de70`, and one real role disagreement, at `0x134fc4`). Neither file was changed.
- How the table was generated from the research function table (row splits, merged
  duplicates, renames) is logged in
  [`../research-notes/S-sequencer/EDIT-LOG.md`](../research-notes/S-sequencer/EDIT-LOG.md).
- Like the FX table, it is not yet in the Ghidra import format of `labels-1.60.json`.

---

## Control-panel function table: `panel-functions-1.60.csv`

A table of **138 rows** that the control-panel research named or identified, in **three
binaries**: the application `EP085_Main_R` 1.60 (`3d1392a6…`, 89 rows) and the two panel MCU
images, `PANELCOM2.mot` 1.60 (`b69add11…`, 28 rows) and `PANELCOM1.mot` 1.60 (`36c8fab3…`, 21 rows).
The `binary` column says which; **MCU addresses are flat-image addresses of the converted
S-record file, not `EP085_Main_R` addresses.** The narrative is in
[`../docs/control-panel/`](../docs/control-panel/README.md).

Columns: `binary`, `address`, `name`, `role`, `confidence`, `findings_or_cycle`. A row can
list several addresses (`a / b`) or a range; the `role` column is the research table's text.
`confidence` cites **control-panel** findings `P-Fxx` in the
[control-panel findings ledger](../research-notes/P-control-panel/findings-ledger.md), and
the last column names the hypotheses (`P-Hxx`) that produced the row. Names are analyst
names, **not** original source names, except where the application's own RTTI gives the
class name (`UIInputManager`, `PanelMicon`, …).

- **1.60 only.** It is not in the Ghidra import format.
- It was generated from the research function table without changing any claim; see
  [`../research-notes/P-control-panel/EDIT-LOG.md`](../research-notes/P-control-panel/EDIT-LOG.md).
