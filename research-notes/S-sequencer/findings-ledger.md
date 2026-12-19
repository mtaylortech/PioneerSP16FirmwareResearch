# Sequencer findings ledger (firmware 1.60) — scrubbed research notes

> **Editor's note.** This is the sequencer research ledger as it stood at the pinned research commit (cycles 001–011,
> findings S-F001–S-F051), copied for traceability: every `S-F0xx` ID cited in [`docs/sequencer/`](../../docs/sequencer/) is
> defined here with its evidence. It is a raw lab record, not a polished document; read
> [`docs/sequencer/README.md`](../../docs/sequencer/README.md) first. Edits are limited to private paths, private folder
> names and references to unpublished files, and are logged in [`EDIT-LOG.md`](EDIT-LOG.md); no claim, number or label
> was changed.
>
> - **Finding IDs are per project.** Sequencer findings are `S-F0xx` (hypotheses `S-H0xx`); in the research workspace they were plain `F0xx` / `H0xx`, and the `S-` prefix is the only change to them. Effects findings are cited as `E-F###`;
>   they are defined in the [effects findings ledger](../F-effects/findings-ledger.md), where they appear as plain `F###`.
> - `harness/models/*.py` are published as [`tools/seq/*.py`](../../tools/seq/); the effects model `ducker.py` cited in
>   E-F197 is [`tools/fx/ducker.py`](../../tools/fx/ducker.py).
> - Other `harness/…` scripts are published unchanged in [`tools/seq/verify/`](../../tools/seq/verify/). `kb/cycles/…`
>   cycle notes and run outputs (`harness/out/…`, critic scratch runs) belong to the unpublished research workspace
>   **(evidence not published)**. The function table (`kb/functions.md`) is published as
>   [`symbols/seq-functions-1.60.csv`](../../symbols/seq-functions-1.60.csv); open hypotheses (S-H0xx) as the open
>   questions in [`docs/sequencer/README.md`](../../docs/sequencer/README.md#open-questions).
> - `target/…` is the researcher's local copy of the 1.60 application (`EP085_Main_R` 1.60, 12,000,396 bytes, SHA-256
>   `3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`); it is not included (see
>   [`docs/firmware-reference.md`](../../docs/firmware-reference.md)).
> - Hash prefixes such as `fdb3f23b…3941` identify emulator/report outputs, not firmware.
> - The two inherited lists at the top are **titles only**, copied as they stood; some titles are cut off mid-sentence in
>   the source. Read the full entry before relying on one. Entries R001–R005 are **[1.50]** facts carried from earlier
>   work; S-F032–S-F035 re-locate the StepData code to 1.60 and refine or correct R001, R002 and the matrix layout.
> - S-F035 finds the serialised `Steps` matrix **track-major**. [`docs/project-format.md`](../../docs/project-format.md)
>   gave step-major indexing (`step*2432 + track*152`); it was corrected to track-major in December 2026 (no claim in
>   this ledger was changed by that edit).

Each entry: claim, label, evidence (command → output, or a source file with its own evidence). 1.60 addresses unless marked
**[1.50]**. New findings of this project are S-F001, S-F002, …

## Inherited from the effects research (confirmed there; cite as E-F###)

These are titles only. Read the full entry and its evidence in the [effects findings ledger](../F-effects/findings-ledger.md) (search for
`**F###`), and its cycle files (evidence not published), before relying on a detail. They are 1.60 results, worker + critic confirmed.

- **E-F003** — CPU / ABI attributes. `confirmed` (attributes)
- **E-F012** — The audio render loop is JUCE's ALSA thread in the app. `confirmed`
- **E-F013** — Static call chain ALSA thread → Master/Send FX processors. `confirmed` (every edge a direct `bl` or a virtual call whose
- **E-F014** — Device/buffer format at the ALSA boundary. `confirmed` unless marked
- **E-F017** — Current/pending FX index and setFxType (InsertFxProcessor). `confirmed`
- **E-F102** — Product graph connections. `confirmed` (capstone + symwalk, 30 rows asserted in the harness; critic whole-.text caller scan)
- **E-F133** — CompositeFxUnit, setFxMode, TrackUnit, the graph wiring and every modelled DSP routine are unchanged 1.50 → 1.60. `confirmed`
- **E-F137** — MasterTempoQualityManager now counts active inserts. `confirmed` (code, emulated both versions, 70 cases); role `likely`
- **E-F140** — EffectBase object layout; sizeof = 0x1b8; ctor 0x1067d8(this, fs, block, mode). `confirmed`
- **E-F156** — Master/Send tempo feed and slot-52 defaults. `confirmed`
- **E-F162** — Values the manager generates (index ≥ 6 and SYNC/tempo). `confirmed` code (Insert emulated with stand-in converters); formulas open
- **E-F165** — `prj::EffectData` ctor and defaults; selecting a type (s32) copies the live effect. `confirmed` (code + emulation)
- **E-F180** — Insert bypass state is the project property `bBypass` = prj::EffectData +0x29, one per scene per insert slot. `confirmed`
- **E-F182** — The device bypass control and Master/Send. `confirmed` code chain; on-screen naming `likely`
- **E-F183** — SYNC toggle s34 (Insert 0x126c90, Master 0x1208ac, Send 0x12b3b4): what it does. `confirmed` (static + emulated, 9233 + 9100 cases)
- **E-F192** — `ITriggerAndParameterReceiver` slot 2 implementers. `confirmed` (RTTI closure of typeinfo 0x842f48, critic re-run identical)
- **E-F193** — One sender chain: the Sequencer's per-track receiver table. `confirmed` (static provenance + emulation E1, 378 cases, 0 mismatches)
- **E-F194** — Event values passed to the Insert managers. `confirmed` unless marked
- **E-F195** — Sample offset of a trigger. `confirmed` at instruction level; meaning of Δ and L `likely`
- **E-F196** — Dispatch count and context. `confirmed` where emulated (E1 dispatcher, E2 processStep); thread and graph order `likely`
- **E-F197** — What makes a Ducker duck. `confirmed` (E3: real InsertFxProcessor processBlock 0x116860 + real Ducker vs `tools/fx/ducker.py`;
- **E-F198** — The Ducker trigger table has 16 rows (one per track), no bounds check. `confirmed` (worker + critic; static + emulation)
- **E-F199** — Row = track index; FX1 and FX2 of a track share one row. `confirmed`
- **E-F200** — Callback order: Sequencer (pre chain) → all 32 Insert processors (multiTrackUnit, workers joined) → TriggerEraser (post chain), once per graph render. `confirmed` (round 2 removed the JUCE-default dependency)
- **E-F201** — Ducker host rule. `confirmed` for triggers dispatched in the Sequencer's pre-chain node (pattern steps, retriggers, queued realtime
- **E-F204** — All EP085 threads, including ALSAThread and the AudioWorker threads, run with FPSCR FZ = 0, DN = 0, round-to-nearest. `confirmed`

## Inherited 1.50 references (re-locate at 1.60 before relying on them)

Source: an unpublished 1.50 reference workspace (StepData, lock words, project format; its public results are in
[docs/project-format.md](../../docs/project-format.md)), summarised in the [effects findings ledger](../F-effects/findings-ledger.md) as R001–R005:

- **R001** Step lock word = `[vct:2 | value22 signed | idx:8]`, `value22 = round(v*2097151)`. Empty = packed −32768 sentinel
- **R002** FX lock slot = `23 + 6·unit + T[fxIdx]`. T = 72 signed bytes at [1.50] 0x8a8fa0, mapping FxParamIndex 0–71 to sub-slot 0–5.
- **R003** FX AsIndex writer [1.50] 0x34f3f0 switches on fxIdx 0–71. 49 non-default cases: 0–10, 23–34, 41–45, 50–54, 56–71.
- **R004** `likely` (1.50): FxParamIndex is one flat list of per-effect-type parameters (~14 groups).
- **R005** The storage paths are identical in 1.60 (59/59 anchors, storage study T7 §5, evidence not published; summarised in [docs/storage.md](../../docs/storage.md)). Their matching method, an addresses-only

## Findings of this project

- **S-F001** — Sequencer RTTI and its 9 vtables. `confirmed` (cycle 001; worker `harness/H001_sequencer_object.py`, critic
  independent capstone reads). Typeinfo 0x85e96c = vmi `9Sequencer`, 9 public non-virtual bases. Sub-object → interface →
  vtable address point (this-adjust): +0x00 IAudioProcessor (juce::AudioProcessor) 0x85e4dc (0, 146 slots); +0x80
  ISequenceParameter 0x85e72c (−0x80); +0x84 IStepSequenceEditor 0x85e74c (−0x84); +0x88 IRealTimeSequenceEditor 0x85e7dc
  (−0x88); +0x8c ISequencerTransport 0x85e804 (−0x8c); +0x9c IScenePatternSwitchListener 0x85e8ac (−0x9c); +0xa0
  ISceneEditListener 0x85e8d0 (−0xa0); +0xa4 ITrackListener 0x85e938 (−0xa4); +0xa8 ILfoProcessor::ListenerOnFullTrigger
  0x85e954 (−0xa8). Primary slot 3 = 0x191130 (prepareToPlay), slot 5 = 0x191218 (processBlock), slot 116 = 0x1963fc
  (returns +0x23c). IRealTimeSequenceEditor slot 5 = thunk 0x1901b0 → 0x1901b8. ISequencerTransport slot 3 = thunk 0x198184
  → 0x19818c, slot 5 = thunk 0x198550 → 0x198558. All slot targets: `harness/out/H001/report.json` → `vtables`.
- **S-F002** — sizeof(Sequencer) = 0x1890; one construction site; ctor arguments. `confirmed` (cycle 001; emulated ctor E1 +
  critic scan). HTAS slot 55 0x1bc8d4: `movw r0,#0x1890` @0x1bd0f0 → `_Znwj` @0x1bd10c → `bl 0x19484c` @0x1bd138 → stored at
  sys+0x598 @0x1bd14c. Only one direct call to 0x19484c in .text; the second ctor body 0x195294 has no callers. Arguments:
  this, r1 = HTAS vt+0xc4 result (sys+0x204, config), r2 = sys+0x58c, r3 = sys+0x588, [sp] = sys+0x578, [sp+4] = sys+0x5c8,
  [sp+8] = sys+0x5e8 (+0x80 if non-null, else 0), [sp+0xc] = caller's [sp+0x28]. Stored at Sequencer +0x1c0 (sys+0x588),
  +0x1c4 (sys+0x578), +0x1c8 (sys+0x5c8), +0x214 (sys+0x5e8+0x80). Class names of these objects (from their vptrs, worker
  only): sys+0x588 = PlayHeadManager (vptr 0x861314), sys+0x578 = ClockManager (vptr 0x860ebc), sys+0x5c8 = Swing (vptr
  0x861564), sys+0x5e8+0x80 = MetroPlayer's IMetroPlayer (vptr 0x84c0bc) — `likely` (critic did not re-derive). Emulated
  ctor dump: `harness/out/H001/ctor_dump.txt` (defaults: +0x230 = 4.0, +0x248 = 44100.0, +0x270 = 0.25, +0x278 = 120.0).
- **S-F003** — Sequencer block-timing fields. `confirmed` (cycle 001; emulation E2/E3/E3b of prepareToPlay and the processBlock
  prologue, 1200 blocks × 4 tempos bit-exact; critic re-ran, identical report sha256 `fdb3f23b…3941`, and checked the
  writers statically).
  - +0x248 double fs (ctor 44100.0; written by prepareToPlay 0x191150).
  - +0x250 int n = block size (prepareToPlay 0x191170; also T[0] of the receiver table @0x191178).
  - +0x260 double = n/(60·fs) (prepareToPlay 0x1911d0).
  - +0x278 double tempo copy (BPM): refreshed every block from ClockManager vt+0x2c (slot 11 0x1a6b28 returns ClockManager
    +0xd0) at 0x19134c/0x19135c; ctor 120.0.
  - +0x258 double L = block length in quarter notes. Two writers: state ≠ 1 → 0x1913c0 L = (+0x260)·(+0x278) =
    n·BPM/(60·fs); state 1 → 0x19183c L = PlayHeadManager vt+0x1c (slot 7 0x1a8670)(0).
  - +0x1d0 ptr receiver table (new 0x284, E-F193; ctor writer 0x1951c4).
  - +0x1d4+4t ITrack* ×16, written by Sequencer_setTrack 0x193570 (called from constructTrack); the stop slot walks them.
  - +0x1b8 single pointer to `SwitchableObject<prj::PatternData, 17>` (assert string 0x85dda8), written by HTAS 0x1bd290
    (result of 0x1834fc([sys+0x590]+0x98)), indexed in processBlock by [+0xb4]+0x68. No per-track pattern pointer was found
    (absence `likely`, not proven).
- **S-F004** — Play state +0x23c (int) and its transitions. `confirmed` code (cycle 001; worker E4/E5 + critic static read of
  transport slot 3 0x19818c, which found three writers the worker's census missed); value meanings `likely`.
  - Ctor 0x194b00 → 0. Transport slot 5 (stop) 0x198558 → 0 (0x198580), zeroes +0x268 and +0x280, resets the 16 retrigger
    records +0x290+0x18t to {0,0,0,−1}, tells PlayHeadManager vt+0xc/vt+0x10 (0, 0).
  - Transport slot 3 0x19818c (r1 = arg): arg ≠ 0 → 1 (0x198210); arg = 0: 0 → 1 (0x1981d4), 1 → 2 (0x1982d0), 2 → 1
    (0x1982a4). Each transition calls PHM vt+0xc(0, new state); 1 → 2 also calls PHM vt+0x10(0, (+0x280)·0.25) and each
    track's ITrack vt+0xc → vt+0x30(0). Listeners at +0x90 (count +0x98) get (old, new).
  - Meaning: 0 = stopped, 1 = playing, 2 = paused — `likely`. Whole-binary uniqueness of these writers: not proven (no
    external writer found in a 254-hit .text sweep; see S-H018).
- **S-F005** — Where the play position lives. `confirmed` (cycle 001; E3/E3b + critic listing of every store into the object
  across processBlock 0x191218–0x192700).
  - Every block processBlock calls PlayHeadManager vt+0x18 (slot 6 0x1a8630)(0) at 0x191330 into a stack pair (block start,
    end; PHM+0xa8+8i / +0x138+8i per the worker's stand-in, `likely`). In state 1 (playing) the Sequencer uses these stack
    copies and L from PHM slot 7; it stores no position double into itself on that path.
  - In state ≠ 1 the Sequencer free-runs its own double +0x268 = fmod(+0x268 + L, +0x230) (0x1913d4; emulated with the real
    1.60 libm fmod, bit-exact vs math.fmod), and helper 0x1936dc may re-wrap it through a pointer (store 0x193794, call
    0x19149c with r1 = &+0x268 when state ≠ 1, a stack copy when state = 1).
  - Ownership: play state in the Sequencer (PHM gets a mirror on every transition); position while playing in
    PlayHeadManager (sys+0x588); tempo in ClockManager (sys+0x578, +0xd0), copied per block to +0x278.
- **S-F006** — Transport-gating flags. `confirmed` code (cycle 001, critic static read); roles `likely`.
  - +0x21a byte: set 1/0 by primary slots 63/64 (0x1962f8/0x19630c, ISceneEditListener thunk bodies). While set, processBlock
    returns immediately (0x191218 → 0x191230 → 0x191710).
  - +0x238 byte: set by slots 65/66 (0x196320/0x196340, IScenePatternSwitchListener bodies) when their arguments differ;
    processBlock then calls PHM vt+0x10(0, 0.0), re-reads the PHM range (0x1917b4–0x1917ec) and clears it at 0x191708
    (`likely` a position reset on pattern/scene switch; S-H010).
- **S-F007** — Who advances the play position, and when. `confirmed` (cycle 002; worker static + E4 real chain with 3 members;
  critic re-read 0x1bd8cc…0x1bd96c, 0x1b8aec–0x1b8d04 and the vtable data words).
  - `PlayHeadManager::processBlock` **0x1a75f8** (PHM vt 0x861314 slot 17; thunk 0x1a75f0 = slot 5 of the PHM+0x10
    IAudioProcessor vt 0x861368) advances the position. Sequencer::processBlock 0x191218 only reads head 0 (S-F005).
  - Pre ProcessorChain sys+0x3ac, members appended (push_back 0x1b8c54, r2 = −1) and run forward by 0x1b8aec (vt+0x14) in
    this order: sys+0x5f8, sys+0x5fc+0x18, **ClockManager+8**, **PHM+0x10**, sys+0x594, sys+0x590, sys+0x5a4+0x10,
    **Sequencer**, sys+0x610. So per callback: ClockManager → PHM → … → Sequencer. PHM/CM processBlock are reached only
    through their vtables (no direct `bl`). That the six un-emulated members do not touch the clock is `likely`.
  - The clock runs from construction on: the PHM ctor sets FlexibleClockGenerator (sys+0x584) run flag +0x3a via FCG slot 5
    (0x1a8434); no CM/PHM code calls the stop slot (critic). Head 0's 0 → 1 transition resets the clock to ppq 0, unless the
    reposition byte PHM+0x330 (slot 4) was set in the same block (critic). Device behaviour `likely`.
- **S-F008** — Clock law (internal sync), bit-exact. `confirmed` (cycle 002; real CM/Nudger/FCG/SCG/PHM ctors and processBlocks
  emulated, E1 4,900 blocks at 120 / 93.7 / 174 / 60.5 / 133.33, a 120 → 97.3 change and a 250 → 220 clamp, plus a transport
  run; `harness/H002_block_loop.py`, report sha256 `3333c0eb…dafb`, worker and critic identical; model
  `tools/seq/seq_clock.py`, 0 mismatching blocks; critic's own re-implementation matched 3 further cases). Order as the
  code evaluates it:
  ```
  bpm   = clamp(tempo ± nudge, 60, 220)      # ClockManager_processBlock 0x1a5e28 → Nudger_apply 0x1a7140 (nudge 5.0)
  spb   = ((1.0 / bpm) * 60.0) * fs          # SimpleClockGenerator 0x1a5c40/0x1a5c44; fs = .data double [0xb70e40] = 44100.0
  bps   = 1.0 / spb                          # 0x1a5c58
  ppq_k = (double)n * bps + ppq_{k-1}        # 0x1a5d4c/0x1a5d64, SCG +0x60 (accumulated)
  d_k   = ppq_k - ppq_{k-1}, 0.0 if < 0      # PHM 0x1a765c / 0x1a7770
  ```
  - Tempo: CM reads the project tempo through CM+0xc0 (= sys+0x58c+0x3d0) and copies it to CM+0xd0 (the value the Sequencer
    copies to +0x278, S-F003). The nudged/clamped value goes to SCG setBpm 0x1a54b0 as a pending value, applied at the next
    update (0x1a5ae0: +0x28 = bpm, +0x30 = 1/bpm). CM+0xd0 keeps the unclamped tempo (250 stays 250).
  - n = the PHM buffer's sample count ([buf+4] @0x1a7648). fs is copied from 0xb70e40 into SCG+0x20 every update; all .text
    literals into 0xb70e28…0xb70e48 are reads — fs constant is `likely` (a computed-address write is not excluded).
  - Sync-mode default 4 (0x1a6800; setting 0x2d: 0xf2 → 2, 0xf3 → 1, 0xf1 → 3, else 4) takes the internal path.
  - **Validity domain:** internal sync, SCG loop off (+0x98 = 0), n = 64, nudge mode 0. The model's not-running FCG branch
    differs from the code (0x1a448c) and is not validated.
  - Consequence: **L is not n·BPM/(60·fs)** while playing; it is d_k, which differs from it by a few ulps (equal in 0–9 of 691
    playing blocks per tempo; 7–12 distinct values per tempo). A bit-exact model must accumulate: the counter form
    (64·m)·bps differs in 11,968–11,985 of 12,000 blocks; the accumulated drift after 12,000 blocks is ≤ 9.7e-12 QN
    (≤ 2.2e-7 samples) (E3, critic recomputed with Fraction).
- **S-F009** — PlayHeadManager head law and layout. `confirmed` (cycle 002; E1 field comparison, critic static read of
  0x1a75f8–0x1a7890 / 0x1a7498).
  - 18 heads i = 0…17: start +0xa8+8i, end +0x138+8i, L +0x1c8+8i, length +0x258+8i (ctor 4.0), state +0x2e8+4i (slot 3
    0x1a85f0), reposition byte +0x330+i (slot 4 0x1a85fc). The Sequencer uses only head 0; users of heads 1–17 unknown.
  - Head state switch (0x1a76a0–0x1a76c8): 0 → start = L = end = 0; 2 (pause) → start = end_{k−1}, L = 0; 3 → start = 0,
    L = d; otherwise (1) → start = end_{k−1}, L = d. Then 0x1a7498: end = start + L if start < 0, else fmod(start + L, len).
  - **Loop wrap** is that fmod. len is set by the Sequencer every block, after PHM ran: PHM slot 2 0x1a8768 setLength(0,
    PatternData+0x28 × 0.25) @0x191314, which recomputes end at once. E2: lengths 1.0 / 3.0 / 3.25 / 4.0 QN × 3 tempos ×
    3,000 blocks, 47 straddling blocks, 0 mismatches; critic: shrinking the pattern below the position mid-play also matched.
  - +0x344/+0x348 = 16th index of start/end, trunc(4·(start + 4k)) − 16k with k = +0x34c = 1; the Sequencer copies it into
    +0x280 (S-F003 table). +0x90 = FCG, +0x94 = MidiManager IMidiSysMsgSender (vt 0x8472ec).
  - Head 0 calls IMidiSysMsgSender slot 2 (1, 0) when start + L crosses a 1/24-QN boundary, then latches for one block (code
    reproduced bit-exactly in E1); meaning "24-ppqn MIDI clock out" `likely` (S-H016).
- **S-F010** — Sequencer step window tests. `confirmed` (cycle 002; worker E4, critic decoded both and ran an independent
  predictor: 81/81 dispatches).
  - Candidate steps **0x19386c**: reads head-0 end through PHM slot 9 (0x1a8660) @0x193910, f = fmod(4·end, 1.0); f < 0.5 →
    candidates {i−1, i, i+1}, else {i, i+1, i+2}, i = current 16th index, wrapped modulo the step count (Sequencer vt+0x240);
    returns the programmed StepData of those indices (PatternData+0x2c[t] + 0x98·s). A step whose time leaves this window can
    never fire (relevant to S-H003–S-H005).
  - In-block test **0x1936dc**(&pos, &L, &t, &len): pos ≤ t < pos+L; if len ≤ pos+L: (pos ≤ t < len) or (t < pos+L−len);
    if len < pos: pos := fmod(pos, len) through the pointer, no hit.
  - Δ **0x1937a0**(&pos, &t, &len) = t + (len − pos) if pos > t, else t − pos. Both use Sequencer +0x230 as len.
  - Offset = clamp(trunc((double)n·Δ/L), 0, n−1) (0x191e4c…0x191e88), as E-F195; E4: all 14 pattern dispatches incl. the
    loop-end block at the predicted (block, offset).
- **S-F011** — Order inside Sequencer::processBlock while playing. `confirmed` (cycle 002; E4 real chain, 892 playing blocks all
  matching one order; critic: no dispatch outside these phases). PHM s2 setLength → PHM s6 range → CM s11 tempo → PHM s10
  16th → state-1 branch 0x1917f0 → PHM s7 L → loop-start test (0x1936dc @0x1918a8) → **pending realtime list** (0x190f58
  count, loop 0x19197c) → **pattern steps** (collect 0x19386c → per candidate stepTime 0x19401c → Swing s4 0x1a8968 → in-block
  → Δ → processStep 0x19412c → dispatch 0x199ae0) → **retrigger loop** 0x1913e8…0x1915b8 → 0x1c3d38 (+0x1cc) → tail
  0x1916cc → ThreadBox bind 0x504b58 → **task drain** 0x504eec. E-F196's order holds. A realtime hit made on the audio thread
  between blocks is queued and dispatched in the next block from the pending loop at offset 0, before the pattern steps.
- **S-F012** — Step time law. `confirmed` (cycle 003; worker `harness/H003_step_time.py` S1 137 instruction assertions + E1
  24,576 direct calls of the real 0x19401c, 0 mismatches vs `tools/seq/seq_steps.py`; report sha256 `5ecacbba…fb95`,
  critic re-run identical, critic's own read instruction by instruction, and REA `search_bytes` found no stored pointer to
  0x19401c, so its 4 direct callers are complete).
  - `Sequencer_stepTime` 0x19401c(this, StepData* sd, nudgeFlag, swingFlag) → double, in evaluation order:
    ```
    t = (double)sd.step * 0.25                 # header +4 (@0x194030); 0.25 = vmov immediate @0x19401c, not a field
    if nudgeFlag: v = getAsIndex(sd, 10)       # 0x3533bc @0x1940a4; empty (−32768) → SequencerData(+0x178+4·sd.track)+0x2c
                  t = t + v * (1/192)          # non-fused vmla @0x1940c0, pool 0x194118
    if sd.step == 0 and t < 0: t += +0x230     # vaddmi @0x194060 (pattern length in QN)
    if swingFlag and +0x1c8 != 0: t += Swing_s4(t)   # 0x1a8968 via vt+0x10 @0x194084 (S-F013)
    ```
  - Callers: processBlock 0x1919cc (pending realtime), 0x191cf8 (pending merge), 0x191e04 (pattern candidates) pass (1, 1);
    processStep 0x194678 passes (1, 0) for the retrigger record time. **No pattern/track step length or scale input exists on
    this path**: the step length is the constant 0.25 QN. The only scale-like field nearby, the metronome ratio +0x270, is
    never read by stepTime/collect (E3a: 4 values, identical dispatch digests). A "scale" acting on the clock instead is not
    excluded (S-H005/S-H006). The time comes from the header step field, not the array slot (E1, free-standing StepData).
- **S-F013** — Swing offset law. `confirmed` code + emulation (cycle 003; worker read and E1 with amounts 0 / 37 / 100; critic case
  F, swing 50, and case H, swing 23, through the real processBlock, bit-exact). `Swing_s4` 0x1a8968(t):
  f = t − trunc(t); w = f/3 on [0, 0.25], 1/12 − (f − 0.25)/3 on (0.25, 0.5], (f − 0.5)/3 on (0.5, 0.75],
  1/12 − (f − 0.75)/3 on (0.75, 1]; offset = (amount/100)·w, amount = int at **(Swing+4). Applied to the already-nudged time.
  Where the amount comes from in project data and its range: open (S-H004).
- **S-F014** — Bit-exact step dispatch model. `confirmed` (cycle 003; worker E2: real chain CM → PHM → Sequencer, 120 / 93.7 /
  174 / 60.5 / 133.33 BPM × 13 / 16 / 64 steps, 78,919 blocks, **11,845 dispatch events** identical in order, plus every block
  range, candidate list and 3,544,771 stepTime values; critic's independent predictor `<critic scratch run>`
  and `seq_steps.py` both matched 8 further cases, 24,500 blocks, 3,233 events: 61.3–219.9 BPM, 4 / 7 / 32 / 48 / 63 steps,
  random holes, ignored tracks, all 7 types, nudges ±96, track default nudges ±20, swing 23 / 50, mid-play length changes).
  - `tools/seq/seq_steps.py` (imports only `math` and `seq_clock`; reads no emulator state) predicts every dispatch
    (block, track, step, type, offset). Per block: pos/end/L/i from head 0 (S-F008/S-F009); if len < pos, pos := fmod(pos, len)
    once; collect 0x19386c (S-F010 window; N = slot 144 = +0x22c; N = 1/2/3 → fixed sets {0}/{0,1}/{0,1,2}); per candidate
    stepTime(1, 1) → in-block → Δ → offset → processStep → dispatch.
  - **Order in a block:** collect walks tracks ascending (skipping tracks whose byte +0x21b+t ≠ 0) and pushes each track's
    (third, second, first) candidate if `StepData_isProgrammed` 0x351128 (track ≠ −127, step ≠ −126); the pattern loop walks
    the vector last → first (0x191dbc…0x191de8). So dispatch is **track 15 → 0, and window order within a track** (ascending,
    except at the loop wrap where step N−1 comes before step 0).
  - **Validity domain:** internal sync, n = 64, fs = 44100, locks 11/12 (retrigger) empty, no pending realtime items, +0x238
    (pattern-switch byte) = 0, no mute; receiver vt+0x40 = 2 branch not exercised.
  - Nudge and the 3-index window (critic ran the worker's probe on the real code; 120 BPM, 16 steps, step 8, lock 10 = v):
    the step fires for v ∈ −72…−54, −42…66 and 96, never for −96…−78, −48 and 72…90 (steps of 6). A nudged step can
    therefore be lost at specific values, not only beyond a threshold (for S-H005).
- **S-F015** — Offset law at the edges. `confirmed` (cycle 003; worker E2 edge counts, E4a real instructions 0x191e4c…0x191e88 on
  chosen inputs, E4b; critic proof).
  - Offset = clamp(trunc((double)n·Δ/L), 0, n−1) (E-F195, S-F010). In E2: 346 events at offset 0 (225 with Δ = 0, the
    transport-start block), 271 at offset 63 with raw 63, 25 loop-wrap blocks with 375 events, 0 raw ≥ 64, 0 raw < 0.
  - **Lower clamp unreachable** from the pattern loop and the pending merge: in-block 0x1936dc rejects t < 0
    (0x193700–0x193708) and returns early if len < pos, so every hit has Δ ≥ 0.
  - **Upper clamp:** raw 64 needs Δ to round up to ≥ L. With nudge = swing = 0 (t = k/4, pos ∈ [0, len)) every Δ is exact
    (Sterbenz) and the clamp is unreachable (critic's argument). With non-zero nudge/swing it is not excluded (`likely`
    never). E4b only shows the clamp instruction is live in the real processBlock (raw 64 → offset 63) under an artificial
    negative head position (PHM setEnd(0, −x)) that no known caller produces.
- **S-F016** — Pattern length / step count source. `confirmed` (cycle 003; worker static + E3c length changes 16 → 13 → 64 → 5
  and 13 → 4 → 37 mid-play, 0 mismatches; critic read 0x35e030–0x35e070, 0x353bc4, 0x35428c, 0x359284, 0x1925ac, 0x1923b8
  and REA decompile of 0x1925ac).
  - One source field: **PatternData+0x28** (u8), the value byte of a length object at PatternData+0x24 built in
    PatternData_ctor 0x35de70 by 0x353bc4: lower limit 4 (@0x35e050), upper limit prj::Config+0x14 (static 0xf5366c, ctor
    0x359284 stores 64), default/initial 16. Setter 0x35428c clamps to [4, 64] with a log. Range **4…64 steps, default 16**
    (that Config+0x14 stays 64 is `likely`: only its ctor write was found).
  - Run-time copies: PHM head-0 length = PatternData+0x28 × 0.25, set every block at 0x191314 (S-F009); Sequencer +0x22c (int
    N) / +0x230 (N × 0.25 QN), used by collect (slot 144 0x196628) and in-block/Δ, written by prepareToPlay
    (0x1911b8/0x1911dc), slot 143 0x1925ac and the processBlock tail 0x1916bc/0x1916c4. The tail copies when the block is the
    loop-end block (16th of end = 0 and i ≠ 0) or when +0x22c ≠ PatternData+0x28 read at block start; the same branch calls
    0x1937c8 (sets +0xe2c+0xa0·t = 1 for all tracks, role unknown).
  - **Slot 143** (the Sequencer's own setter): off the audio thread it posts an IAsyncTask (+0x1850; run 0x1923b8 → slot 143)
    that runs in the task drain after the tail; there it calls 0x35428c and writes +0x22c/+0x230 in the same call, so through
    slot 143 **there is no lag block**. It stores its *unclamped* argument into +0x22c (0x192754/0x192760), so N outside 4…64
    reaches collect for at least one block if any caller passes one (caller range unknown). Growing the length copies
    existing steps into the new range (0x350960/0x350e28).
  - If PatternData+0x28 changes without slot 143, PHM wraps at the new length in that block while the window and in-block
    test use the old one until the tail copies it (`confirmed` code + E3c). Whether the device ever does this (pattern switch,
    project load) is `guess` (S-H010).
  - stepTime and collect take **no per-track length or scale**: one N for all tracks; the only per-track inputs are the step
    arrays PatternData+0x2c[t], the ignore byte +0x21b+t and the default nudge (worker static + E3b; critic case B/E).
    Whether per-track length exists elsewhere is open (S-H005, S-H022).
- **S-F017** — Swing amount source: one per-project value. `confirmed` (cycle 004; worker `harness/H004_swing.py` S1 85
  instruction assertions + E1, report sha256 `9ca8df84…b508`, critic re-run identical and own capstone reads under
  `<critic scratch run>`).
  - Chain: Swing (ctor 0x1a8d70: +0 vptr 0x861564 `5Swing : 6ISwing`, +4 int** cell, +8 magic 0x5e715e28; new 0xc; sole
    caller 0x1bd0ac in HTAS slot 55) is built with cell = **ProjectManager+0x3d8** (PM = sys+0x58c, new 0x3f8, ctor 0x342734),
    stored at sys+0x5c8 and passed to the Sequencer ctor → Sequencer+0x1c8. The PM ctor embeds a prj::ProjectData at
    **PM+0x198** (ctor 0x339448 @0x3428f8) and sets PM+0x3d8 = &PD+0x48 via 0x359d10 (@0x3429dc–0x3429e4; neighbours 0x359cf8 →
    PM+0x3d0 = &PD+0x50 tempo, 0x359d04 → PM+0x3d4 = &PD+0x45).
  - **Amount = int prj::ProjectData+0x48, property `swingRate`** (Identifier 0xf61dc4, string 0x8a5578; descriptor vt
    0x8a38d0 slots 2–6 = load 0x338e8c / save 0x33874c / reset 0x336868 / copy 0x335920 / debug text 0x336128).
  - **Per project, not per pattern/track/scene; no track opt-out.** No other direct store re-points PM+0x3d8 (critic: 17
    `#0x3d8]` stores in .text, none stores an X+0x48 pointer; 0x359d10's only other caller 0x3430bc sits in an uncalled twin PM
    ctor 0x342dfc); no word reference to 0x359d10 or 0x1a8d70; no per-pattern/track/scene swing or swing resolution string in
    the file (8 "swing" strings + `p0523_headgroove.png`, a UI image); E2 offsets are track-independent. A computed-address
    write is not excluded. PM also holds a second ProjectData at PM+0x270 that Swing does not read (role unknown, S-H025).
- **S-F018** — Swing range, default, setter and UI. `confirmed` (cycle 004; worker S1/E1, critic reads).
  - `Swing::setSwing` slot 3 0x1a8a50: clamps to **[0, 100]** (int, `subs/blt` → 0 @0x1a8bb0, `cmp #0x64/bgt` → 100 @0x1a8af8),
    logs "setSwing : lowerLimit=0 / upperLimit=100, value=…", stores directly to PD+0x48 (@0x1a8a70; no lock, no task post).
    getSwing slot 2 0x1a8958; getSwingPpq slot 4 0x1a8968 (S-F013). Reached by IAudioSystem slot 7 (thunk 0x1b9134 → 0x1b913c,
    returns sys+0x5c8).
  - **Default 0** (0x34ee20 → store 0x339a44 in the ProjectData ctor; real reset slot gives 0 in E1).
  - The project-load path 0x338e8c stores int(var) **unclamped** (`confirmed` code); whether an out-of-range file value reaches
    playback is `guess` (S-H026).
  - UI: BpmQuantizePopupWidgetController (vt 0x86a124) slot 18 0x1eb998 does setSwing(clamp(getSwing() + delta, 0, 100)) then
    redisplays; 0x1ec4a0 / 0x1ec474 are a clamped set / get via IAudioSystem slot 7. Delta = 1 per encoder detent and a
    "SWING n %" display (images `f_1_p0369_swingpercent`, `f_1_p0189_swing`) are `likely`.
  - At amount a an un-nudged odd 16th is delayed by (a/100)/12 QN; at 100 that is 1/12 QN = 1/3 of a 16th (41.667 ms,
    1,837.5 samples at 120 BPM), a 2:1 shuffle; even 16ths never move (E1: 33,626 real s4 calls, 0 mismatches).
- **S-F019** — Swing in processBlock, bit-exact. `confirmed` (cycle 004; worker E2: real chain CM → PHM → Sequencer with the
  amount set only through IAudioSystem slot 7 → setSwing, 14 cases, 57,558 blocks, **9,501 dispatch events**, amounts 0 / 23
  / 37 / 50 / 64 / 77 / 100 plus requests 150 → 100 and −20 → 0, 60.5 / 93.7 / 120 / 133.33 / 174 BPM, 13 / 16 / 64 steps,
  one case with nudges ±96; critic's 4 extra cases, 2,892 events, and a closed-form predictor; 0 mismatches vs
  `tools/seq/seq_steps.py`, which now takes the amount as a constant or per-block schedule and models the setSwing
  clamp).
  - **Mid-play change:** the new amount is read by the next processBlock (direct store, no lag block; device thread timing
    `likely`). Because the swing term moves an odd step's time, a change can **double-fire** an odd step (raise 0 → 100 while
    the playhead is between its unswung and swung time: critic case, step 1 fired at block 94 and again at block 122) or
    **drop** it for that loop (lower 100 → 0 after its unswung time has passed; worker's block-1500 entry). The real code and
    the model agree on both. ("First changed dispatch = next odd step reached" is refuted as a general rule.)
- **S-F020** — Swing also acts on retrigger repeats. `confirmed` (cycle 004; worker E3 at intervals 1/8 and 1/6 QN, amounts 0 /
  50 / 100; critic odd-step case).
  - The retrigger record time is unswung (processStep 0x194678 → stepTime(sd, 1, 0), S-F012), but the processBlock retrigger loop
    loads Sequencer+0x1c8 **without a null check** (0x191448), calls Swing slot 4 on the record time [+0x298+0x18t]
    (@0x191468) and adds it (`vadd` @0x191488) before the in-block test; the record advances by fmod(t + interval, len)
    unswung (0x191594–0x1915a0). So each repeat is swung individually on an unswung grid anchored at the step's unswung time:
    on odd step 5 at swing 100 (interval 1/8, 120 BPM) the hit is at 1.3333 QN and the repeats at 1.4167 / 1.5 / 1.6667 QN.
  - Swing is applied on the pattern and pending-realtime stepTime(1, 1) paths (S-F012; pending path code only) and here; no
    LFO/FX/MIDI/CC user of Swing or `swingRate` was found (`likely`: an ISwing* cached from IAudioSystem slot 7 would escape the
    scans).
- **S-F021** — Per-step nudge = lock 10, and its priority over the track default. `confirmed` (cycle 005; worker
  `harness/H005_nudge_track_timing.py` S1 98 instruction assertions + E1, report sha256 `48265bcb…4ef1`, critic re-run identical
  and own reads of 0x3533e4 / 0x1940a8; critic cases c5/c6).
  - Lock 10 is the lock word at StepData+0xc+4·10 = **+0x34**; getAsIndex 0x3533bc returns the signed 22-bit field
    (`sbfx #8, #0x16` @0x3533e4). setAsIndex 0x351814 does **not clamp** it (generic path, value & 0x3fffff): −2097152…2097151
    round-trip, larger values wrap. Empty = −32768 (writing −32768 reads back as empty). Unit 1/192 QN (S-F012).
  - stepTime @0x1940a8 `cmn r0, #0x8000` / `beq` → default: **any non-empty lock 10, including 0, replaces the track default**
    (no sum). E1: 84 real cases (e.g. lock 0 with default 13 → t = 0.75; empty → 0.8177). The UI readers 0x2fb874 / 0x2fc740 use
    the same order.
  - The step editor limiting lock 10 to −47…+47 is `likely` (data-driven UI range, S-F022; widget not emulated). That realtime
    recording (setRealTimeSequenceData 0x1901b8 @0x190614 / 0x190cfc / 0x190d70) writes the quantise residual into lock 10 is
    `guess` (S-H013).
- **S-F022** — Per-track default nudge = prj::SequencerData `offset` +0x2c; range, default, setter, owner. `confirmed` unless
  marked (cycle 005; worker S1/E1/E4, critic reads, typeinfo-name count).
  - prj::SequencerData (typeinfo 0x8ac924, vt 0x8ab830) has exactly **5 project properties**: retriggerCount +0x24,
    retriggerSpeed +0x28/+0x2a (u16 fraction), **offset +0x2c**, stepShiftArea +0x30, transpose +0x34 (critic: 5 descriptor
    typeinfo names `…SequencerDataC1…Function{,_0.._3}`, each debug string once).
  - `offset` descriptor (vt 0x8ab8b0): load 0x36379c (Identifier "offset" 0xf62574, fromVar<int>, unclamped), save 0x369e00, reset
    0x366800 → 0x34ff68 = **0** (also the ctor-side static, caller 0x3745ec), copy 0x361ccc, debug 0x36bca8.
  - Setter: ISequenceParameter (Sequencer+0x80, vt 0x85e72c) **slot 2** thunk 0x19dd7c → 0x19dd84 (track, param, value):
    10 → `str [r3, #0x2c]` @0x19de40, **direct store, no clamp, no task post**; 11 → +0x24; 12 → +0x28/+0x2a via 0x34fcc0. Slot 3
    0x19dea4 getter, slot 4 0x19dfc0 text, slot 5 0x19e1c8 range. E1: −47…47 and 22 storage-only values through real slot 2 →
    real stepTime equal to the model, 6,318 calls, 0 mismatches.
  - Code-declared range juce::Range(**−47, 48**) (constant 0x34ff60, returned by 0x34ff50; only callers ISP slot 5 0x19e240 and
    the UI dispatcher 0x304554 case 6, which uses end − 1) → inclusive **−47…+47** = ±0.2448 QN. Retrigger ranges: count (1, 65),
    speed (0, 9).
  - Owner: HTAS slot 55 stores Sequencer+0x178+4t = ScenePatternDataSet::getTrackDataSet<SequencerData>(t) 0x18329c (same set
    [sys+0x590]+0x98 as the PatternData switch); the same loop fills +0xb8 PlaybackData, +0xf8 AmpEnvelopeData, +0x138 MidiData.
    Each track has a `SwitchableObject<SequencerData,17>` (vptr 0x859d98; +8 = shared index cell = ScenePatternDataSet+8, +0xc 17
    object pointers, +0x50 identity map); current = object[map[*cell]], assertion and object 0 if *cell > 16 (structure
    `confirmed`, emulated on stand-ins). That the cell is the **current scene index** (one default per track per scene) is
    `likely` (class names; cell writer not traced).
- **S-F023** — Nudge × window law. `confirmed` (cycle 005; worker E2 16 cases, 53,490 blocks, 9,059 events, full lock/default
  range incl. storage-only values, 93.7 / 120 / 215 / 219.9 BPM, N 4 / 13 / 16 / 64, swing 0 / 37 / 100, 0 disagreements real vs
  `seq_steps.py` vs rule; critic's independent predictor not using `seq_steps`, 12 cases, 9,370 events, 0 mismatches).
  - Rule: a step with time τ (S-F012) fires in the block [P, P+L) containing τ (wrap-aware in-block test; no hit if τ < 0 or
    τ ≥ len) iff (s − i) mod N ∈ {N−1, 0, 1} when f < ½, or {0, 1, 2} when f ≥ ½, with i = 16th index of P and f = fmod(4·end, 1)
    (`seq_steps.window_fires`, equal to collect's window for N 4…64). Blocks partition each pass, so with static settings a step
    fires **at most once per pass**.
  - Continuum: with d = 4τ − s (16ths, reduced into [−N/2, N/2)), a step fires every pass iff −1.5 ≤ d < 1.5 and never otherwise,
    except within one block (4L 16ths) of d = −1 and ±1.5 (±2 for N = 4), where block boundaries decide. Without swing d = v/48,
    so the UI range is always inside the window.
  - Edge behaviour (all on the real code): (a) **−47 can be lost** (rarely, block-phase dependent) when L > 1/192 QN ⇔ tempo >
    44100·60/(64·192) = **215.33 BPM** at swing 0 (swing raises the threshold slightly); critic: 0 losses at 215.3 / 215.4, losses
    at 217.5 / 219.99; −46 never lost. (b) **Step 0 with v < 0** wraps to len + v/192 and fires at the **end** of each pass, never at
    transport start. (c) **Step 0, odd N, swing a:** swing is added after the wrap and pushes t ≥ len; the step never fires iff
    **|v| ≤ 48a/(300+a)** (v −12…−1 at a = 100; critic N 7 / a 64 → −8…−1), never for even N. (d) **Last step N−1:** v ≤ 47 fires;
    v ≥ 48 → t ≥ len, never fires (only step 0 wraps). S-F014's probe values are special cases.
- **S-F024** — No per-track step length, step count, scale or independent wrap on the 1.60 sequencer timing path. `confirmed` for
  direct code (cycle 005; worker S1 descriptor census + E3, critic single-length-object and string scans). Limits: a
  computed-address reader is not excluded; PHM heads 1–17 (S-H022, deferred) not investigated.
  - No prj:: property is a per-track step length/count/scale/loop length; timing-like names belong to ArrangementData `length`
    (section), MidiNoteData `length`, LfoData, ScaleData (pitch), ProjectData (swingRate, projectBpm, pattern/padQuantizeUnit) and
    SceneData `bpm`. prj::TrackData has 9 properties (trackMode, triggerMode, instrument, chokeGroup, volume, pan, soloSetting,
    muteSetting, colourIndex). The length-object ctor 0x353bc4 has a single caller (PatternData ctor 0x35e068): one length per
    pattern (S-F016).
  - On the timing path stepTime reads only SequencerData+0x2c and processStep only +0x24/+0x28 (retrigger, S-F020); stepShiftArea
    and transpose are read only elsewhere, and E3 (16 different values each, set through the real copy slots) left the dispatch
    digests unchanged.
  - No polymeter / triplet / micro-timing / step- or track-length string exists. SimpleClockGenerator::setTimeSigniture 0x1a5a04
    (→ SCG+0x46) has no direct caller and no stored pointer (never reached `likely`). UI names `ParameterLengthWidget` and
    `f_1_p1148_barstep` are unidentified; nothing links them to timing.
- **S-F025** — Nudges in processBlock, bit-exact; mid-play changes. `confirmed` (cycle 005; worker E4 7 cases, 29,642 blocks,
  4,505 events, 93.7 / 120 / 133.33 / 174 BPM, N 4 / 13 / 16 / 64, swing 0 / 37 / 64 / 100, mixed lock-10 and track-default nudges
  through the real setAsIndex / ISP slot 2 / setSwing, 0 mismatches vs `seq_steps.py` (which now takes per-block track defaults);
  13,564 events with E2; critic c5/c6).
  - A track-default change (slot 2) or a lock-10 change (setAsIndex on live StepData, incl. back to empty) made between blocks
    k−1 and k is used in block k (no lag block). As for swing (S-F019) it can **double-fire** a step (default −47 → +47 at 1.0 QN:
    step 4 fired twice in that pass) or **drop** it (+47 → −47 at 2.0 QN dropped step 8). Domain: n = 64, fs = 44,100, internal
    sync, locks 11/12 empty, no pending realtime items.
- **S-F026** — Project tempo storage: `projectBpm` = double prj::ProjectData+0x50. `confirmed` (cycle 006; worker
  `harness/H006_tempo.py` S1/E1, report sha256 `8c4efd8e…e256`, critic re-run identical and own capstone reads).
  - Descriptor (ProjectData Function_10, vt 0x8a38f8): load 0x336e4c (`fromVar<double>` → `strd` @0x336ef8, **unclamped**), save
    0x336798, reset 0x336cb4, copy 0x3358ec (unclamped, emulated: 250 / 30 / 0 reach PD+0x50, CM+0xd0 and slot 11 unchanged),
    debug 0x335620. **Default 120.0** = 0x34e988 (returns 1200) × 0.1 (0x34e990). No 0.1-BPM quantisation in storage.
  - Owner path: PM accessor 0x359cf8 → PM+0x3d0 = &PD+0x50 → ClockManager ctor `ProjectBpmInfo&` → CM+0xc0 (HTAS
    0x1bcee8/0x1bcef8; E1 checked CM+0xc0 = PM+0x3d0 = &PD+0x50).
  - Writers of PD+0x50: in 0x330000–0x360000 exactly 5 double stores (copy 0x3358fc, reset 0x336cd4/0x336d08, load 0x336ef8, ctor
    0x339aa8); in the ClockManager 4 stores through *(+0xc0): pending apply 0x1a5ffc / 0x1a6024 (S-F027), external sync mode 3
    (Pro DJ Link master +0x8c) 0x1a6070 and modes 1/2 (MIDI master +0x90) 0x1a611c, which copy master+8 into PD+0x50 and CM+0xd0
    each block (addresses only; slave law = S-H016). Limit: stores outside these ranges through a computed address not excluded.
- **S-F027** — The tempo setter and its pending cell; 0-block lag. `confirmed` (cycle 006; worker E1 20 requests × 2 paths, E2;
  critic reads of 0x1a6a6c…0x1a6b3c, vtable 0x860ebc and 0x1a5e28–0x1a6190).
  - ClockManager **slot 5 setTempo(double) 0x1a6a6c** and **slot 10 setTempo(float) 0x1a6af4** store clamp(v, CM+0xa0 = 60.0,
    CM+0xa8 = 220.0) into the **pending cell CM+0xe0** (bounds from HTAS ctor args 5.0 / 60.0 / 220.0 @0x1bcefc…0x1bcf1c). Slot 10
    widens a float (request 97.3 → 97.30000305175781). Slots 5/10 have no direct callers (vtable words 0x860ed0 / 0x860ee4 only).
  - The next ClockManager::processBlock 0x1a5e28, internal path, if pending > 0: clamps again, writes PD+0x50 (0x1a5ffc / 0x1a6024),
    clears pending (0x1a6004 / 0x1a602c), then in the same call +0xd0 = PD+0x50 (0x1a5ed0) and Nudger → +0xd8 / +0xc8. Last request
    before a block wins.
  - Code only (not emulated, S-H016): in sync modes 1/2/3 with a master present, processBlock (0x1a6034–0x1a6188) neither reads nor
    clears +0xe0, so a request stays pending until the first internal-path block.
  - CM+0xe0 stores: processBlock clears, the two ctors (twin 0x1a630c uncalled), slots 5/10. CM+0xd0 stores: processBlock (3 paths)
    and the ctors.
- **S-F028** — Tempo inputs: encoder, tap, audio-input BPM, Nudger. `confirmed` code (cycle 006; worker E1 emulation where marked;
  critic re-read instruction by instruction).
  - All UI tempo writes go through IAudioSystem slot 19 0x32b958 (→ sys+0x578 = ClockManager): 41 direct callers, exactly 5 use
    slot 10 (0x1ea588, 0x1ead58, 0x1eb6f8, 0x1ebb30, 0x1ebec4); the rest read slots 3 / 11 / 12.
  - **BPM/QUANTIZE encoder** (BpmQuantizePopupWidgetController slot 18 0x1eb998, only in sync mode 4, gate `cmp r0,#4` @0x1eba38 →
    step 0x1eb898 → slot 10): cur = f32(+0xd0); coarse step snaps to whole BPM (floorf of round₀.₁(cur + Δ) for Δ > 0, ceilf for
    Δ ≤ 0; 97.3 − 1 → 97.0); fine step (selector 0x3041fc ≠ 0; "shift" `likely`) = cur + Δ·0.1f rounded to 0.1 in float32; clamped to
    [60, 220]. E1: 144 cases, 0 mismatches vs `tools/seq/seq_tempo.py`.
  - **Tap** (TapBPMDetector ctor 0x1a3ee0, tap 0x1a4188 from 0x1eacd0 / 0x1eb600, only in sync mode 4; addInterval 0x1a3fbc; listener
    0x1ea544 → slot 10): d = now − last (ms, currentTimeMillis 0x639188); d > 1500 → reset; d < 60 → ignored (still becomes last);
    otherwise first interval sets mean = d; else dev = |d − mean|, dev ≥ 256 or dev·1000/mean > 167 → reset (tap lost); else
    mean = trunc((count·mean + d)/(count + 1)) int64 ms, count capped at 11; **bpm = 60000.0/mean**, sent as f32 clamped to [60, 220].
    E1: 71 taps / 11 sequences, 0 mismatches.
  - **Audio-input BPM** (0x1eacd4 / 0x1eb678 → IAudioSystem slot 9, RTTI `15AutoBpmDetector`): applied only if 60 ≤ x ≤ 220 and sync
    mode 4 (code; what triggers it `guess`).
  - **Nudger** (amount constant 5.0, HTAS 0x1bcd88 → sys+0x600; mode +0x20 set by slot 3 up +1 / slot 4 down −1 / slot 5 release 0):
    apply 0x1a7140 = clamp(t ± 5, 60, 220), the same range as the setter. Callers of up/down not found (slots have only vtable
    words; UI reaches the Nudger only at 0x1ec0cc / 0x1ec104, both release); momentary ±5 BPM while a nudge button is held is
    `likely`. 0x1ebe88 (clamp(a, 60−b, 220+b) → slot 10) has no references (`likely` dead).
- **S-F029** — Mid-play tempo change: next block, no position jump, bit-exact. `confirmed` (cycle 006; worker E2 real chain
  CM → PHM → Sequencer, tempo changed only through CM slots 5/10, 5 cases, 78,263 blocks, **14,239 dispatch events**, swing 0 / 23 /
  37 / 50 / 100, 13 / 16 / 64 steps, change points between steps / loop end / last 16th / on a step plus 176 random requests in
  50…235, limits 60 / 220 and clamped requests 40 / 250; critic's own 3 cases, 8,657 events; 0 mismatching blocks in every category
  vs `seq_clock.py` (extended only by the verified setter + pending cell) / `seq_steps.py`).
  - A change made between blocks k−1 and k is used **by block k** (all 191 effective worker changes and 14 critic changes). The
    one-block-lag alternative mismatches in every case.
  - Continuity: every playing block's start equals the previous end bitwise and SCG ppq continues as n·bps_new + ppq_{k−1}; no jump
    or rescale. Step times are in QN, so a tempo change only changes how many QN a block covers (that it therefore cannot double-fire
    or drop a step is `likely`, not separately tested).
- **S-F030** — What the Sequencer and FX see. `confirmed` for internal sync (cycle 006; worker E2/E3 incl. real Nudger slots, 1,470
  events bit-exact; critic reads 0x19134c / 0x19135c / 0x1913b0 / 0x19453c / 0x112a48 and provider identity via 0x1128cc @0x112908,
  0x1bbd54 in 0x1bacec called @0x1bda3c).
  - Sequencer +0x278 = CM slot 11 = CM+0xd0 = the **raw** project tempo (not nudged, not clamped: 250 stays 250). Its readers are the
    stopped-state L 0x1913b0, processStep's not-playing time 0x19453c and setRealTimeSequenceData 0x190954; while playing steps are
    timed from PHM L (clock), not +0x278.
  - FX: FxProcessorBase_getTempo 0x112a48 = max(f32(provider vt+0x1c), 0.5) with provider = ClockManager, vt+0x1c = **slot 7
    0x1a6aac = CM+0xd8 = Nudger/clamp result**. UI slot 12 = f32(+0xc8) also shows the nudged value. All change in the block after
    the call. Domain: sync modes 4 and 3; in modes 1/2 +0xd8 = master+8 with no Nudger or clamp (0x1a6114; S-H016).
- **S-F031** — A scene BPM sets the project tempo, through SectionSequencer. `confirmed` code + emulation (cycle 006 round 2; worker
  `harness/H006_scene_bpm.py`, 126 cases, report sha256 `4697ec31…c1c1`, critic re-run identical plus 6 own cases; critic round 1
  found the route).
  - SceneData `bpm` = double SceneData+0x30 (Function_1, vt 0x859b78): load 0x1874f0 (unclamped), copy 0x186bec, reset 0x186a34 → 0.0;
    has = |bpm| ≥ DBL_EPSILON (hasSceneBpm 0x188a44); scene encoder 0x1e6fe8 clamps to [60, 220]; setSceneBpm 0x189c94 writes only
    +0x30. (The ScenePatternManager+0xa4 (has, bpm) listener list has no registered member found; it is not the route.)
  - **Route:** SectionSequencer (sys+0x594, ctor 0x18e54c from HTAS; keeps no CM pointer, appends `__dynamic_cast(CM)` = CM+0x88
    ISectionSequencer::Listener to SS+0x8c) → notifier 0x18fe7c (4 callers 0x18eb34 / 0x18ef84 / 0x18f1ac / 0x18f2b8, member
    pointer = slot 2) → CM 0x1a618c → 0x1a6194 → CM slot 5 → pending → PD+0x50 (S-F027). Value = `clamp[60, 220](f32(bpm))` (97.3 →
    97.30000305175781, 250 → 220, 55 → 60). Ignored in sync modes 1–3. Written into `projectBpm` itself, no separate cell.
  - **(i) Scene switch** — ScenePatternSwitcher 0x18bbb8 calls 0x18f1e0 (IScenePatternSwitchListener s3) only when the scene
    number changes, the switcher is enabled (+0x1c) and the scene/pattern indices are in range. Sends iff (bPlayArrangement
    PD+0x45 = 0 or current section f32 bpm ≤ 0) and has(new scene) and isPlaying (transport vt+0x28 0x196404 → +0x23c == 1).
  - **(ii) Transport event** — Sequencer transport slot 3 (on a state change) and slot 5 (every call, even when already stopped)
    call 0x18eea0 (ISequencerTransport::Listener s3; registered by the SS ctor via 0x1968d8), which has **no isPlaying gate**:
    start/resume with arrangement on and section bpm > 0 → the section bpm (0x18f1ac, and selectSection 0x18e9e0 also sends it at
    0x18eb34 if (int)(bpm·10) ≥ 600 (static {600, 2200} from 0x34e970) and playing); otherwise has(current scene) → the scene bpm.
    Stop with arrangement on first selects section 0 (0x18f0c0), so section 0's scene BPM is sent.
  - **(iii) No restore** when leaving a BPM scene (140 BPM scene → no-BPM scene leaves 140): `confirmed` for these routes
    (handlers return when has = 0; SS holds no CM pointer); `likely` overall (a CM pointer in another object's field not covered).
  - `likely` / `guess`, not promoted: the UI scene pad queues the switcher request; PHM never calls the transport listener; what
    switcher slot 9 is for; selectSection callers 0x18ed28–0x18ee48 / 0x18f45c = section advance; saving after a BPM scene stores the
    scene tempo; a manual tempo change made while the current scene has a BPM is overwritten by the next pause/resume/stop (one
    emulated case).
- **S-F032** — StepData record and header in 1.60. `confirmed` (cycle 007; worker `harness/H007_stepdata_layout.py` E1, 71 PASS,
  report sha256 `ded42c74…4fd`, critic re-run identical plus own unicorn rig and capstone reads).
  - sizeof = **152 (0x98)**: the real ctors StepData() 0x350010 and StepData(type) 0x350600 write exactly bytes 0…151; the matrix
    ctor 0x353bc4 strides 0x98 (`mlas` @0x353c74, malloc 152·64 per track); the save writes 152·64 per track; the v3 reader
    0x354f7c reads 0x98 (`kTotalBytes`).
  - Header: +0 track (empty −127), +4 step (empty −126), +8 trigger type (default ctor 15; typed ctor stores the argument
    verbatim). Then 35 lock words at +12 + 4·slot, empty = `0x3f8000|idx` with idx 0–22, then 5–10 (FX unit 1), 5–10 (FX unit 2).
  - isProgrammed 0x351128 = track ≠ −127 && step ≠ −126 (type ignored; 1,134 cases); isEmpty 0x35114c = its inverse.
  - checkValidity 0x3546d8(sd, int& counter): track ∉ {−127, 0…15} → −127, step ∉ {−126, 0…63} → −126, type not (unsigned ≤ 15 with
    bit set in **0x9f01**, `movw` @0x35476c) → 15; counter += 1 per bad field, log once when it was 0 (4,536 cases). Valid types =
    {0, 8, 9, 10, 11, 12, 15}.
- **S-F033** — Lock-word packing and the five writer/reader families, bit-exact. `confirmed` (cycle 007; worker E2: 68,143 real 1.60
  calls vs `tools/seq/stepdata.py` (struct/math only), 0 mismatches, the same calls through 1.50 code identical; critic own rig).
  - Word = idx bits 0–7 | signed value22 bits 8–29 | vct bits 30–31. Empty value22 = −32768 (so the word is `0x3f800000|idx`; R001
    holds).
  - **OnlyIndex** (raw integer) writer **0x351814** / reader **0x3533bc**: idx 5–8 not written (reader → −32768); idx 1–3 split
    v = 1,411,200·q + r, q = trunc(v / 1,411,200) into companion slot 16/17/18 (table 0x8ab188; q = 0 → −32768), r in its own slot,
    reader adds back unless the companion is −32768; other idx → slot idx & 0x7f (no bounds check), value & 0x3fffff (no clamp).
    **Name correction:** earlier text (S-F012, S-F021, S-F022, kb/functions.md (published as symbols/seq-functions-1.60.csv)) called this pair "setAsIndex / getAsIndex"; the facts
    tested on those addresses stand.
  - **AsFloat** 0x3518d4 (idx 5–8): trunc(v) = −32768 → empty; else round-half-even of f32(v × 2097151.0f) (via + 1.5·2⁵²), stored as
    the low 22 bits — values outside ±1 **wrap**, not saturate (1.5 → −1048578, 2.0 → −2); ±inf and most NaNs → 0, NaNs with low
    payload bits (0x7fc00001, 0x7f800001) → −1. Reader 0x353424 = f32(trunc(field)) × f32 0x35000004 (1/2097151). R001's
    "round(v·2097151)" is refined: saturating clamp, truncation and double-precision product were each refuted (474 / 530 / 200
    disagreements of 1,612).
  - **AsIndex** 0x351964 (idx 5–8; i, bool b): v = f32(i − lo)/f32(hi − 1 − lo) with juce::Range (lo, hi) by idx/b, then the
    AsFloat tail; reader 0x353480 = round(lo + f32(f32(v/2097151)·(hi − 1 − lo))). Ranges: idx 5/6/7 (0, 128) both b; idx 8 writer
    b = 1 → (0, 12), b = 0 → (0, 128), **reader always (0, 12)**.
  - **FX** AsFloat 0x351b94 / AsIndex 0x351c70 (switch 0x351c90) and readers 0x35357c / 0x3535dc (switch 0x353618): slot
    **23 + 6·unit + T[fxIdx]** (unit unchecked); FxAsIndex writes only the 49 ranged cases (fxIdx 0–10, 23–34, 41–45, 50–54,
    56–71), readers return the raw field otherwise; FX 0 (0, 10)/(1, 101) consistent; FX 5 writer b = 1 → (0, 7) but reader
    b = 1 → (1, 101). Code facts `confirmed`; whether the writer/reader range mismatches (idx 8, FX 5) are reachable or bugs is
    `guess` (S-H008).
- **S-F034** — The 1.50 StepData code re-locates one-to-one to 1.60 with identical bodies. `confirmed` (cycle 007; worker S2 masked
  token hash, unique over 24,498 1.60 / 24,511 1.50 function starts, plus callee/string checks; critic raw word diff of 17 pairs:
  only `bl` targets, pool/jump-table address words and code-address `movw` halves differ).
  - [1.50] → 1.60: OnlyIndex 0x34ef94 → 0x351814; AsFloat 0x34f054 → 0x3518d4; AsIndex 0x34f0e4 → 0x351964; FX AsFloat 0x34f314 →
    0x351b94; FX AsIndex 0x34f3f0 (switch 0x34f410) → 0x351c70 (0x351c90); FX reader switch 0x350d98 → 0x3535dc (switch 0x353618);
    validator 0x351e58 → 0x3546d8; isProgrammed 0x34e8a8 → 0x351128; initialisers 0x34dd80 → 0x350600, 0x34d790 → 0x350010;
    tables 0x8a8f90 → 0x8ab188, 0x8a8fa0 → 0x8ab198 (bytes equal); 22 more cluster functions (readers, copy-ctor, operator=,
    matrix ctor, setLength, save/load, three version readers, validator) identical. No 1.50 anchor lacks a counterpart.
  - Trigger-type setter [1.50] 0x190500 → **0x19bfc4** = Sequencer primary vtable slot 80 in both (vt 0x85b78c / 0x85e4dc); the
    only change is the ThreadBox offset +0x18a0 → +0x1850.
  - **T** (72 signed bytes) = [0,1,2,3,5, (0–5)×6, 0,1,2,3,5, 0,1,2,5, 0–5, −1, 0,1,2,5, 0–5, 2,3,0,1,5]; **T[56] = −1** is the only
    negative entry, so an fxIdx 56 lock goes to slot 22 + 6·unit (unit 0: ParamIndex slot 22, overwriting its idx byte with 56;
    unit 1: slot 28). **R002's "0–71 → 0–5" is wrong for fxIdx 56** (in 1.50 too). Reachability `guess` (S-H008).
- **S-F035** — Step matrix layout, in memory and in the `Steps` blob. `confirmed` (cycle 007; worker static reads at five Sequencer
  sites + E3 real 1.60 setter 2,048 calls and FX reader 4,096 reads; critic static re-read and decode of a real device-written
  project file, private, not cited by name).
  - PatternData+0x24 is the step-matrix object (ctor 0x353bc4, single caller the PatternData ctor): +0 tracks 16, +1 max steps 64
    (also the per-track array size), +2 lower limit 4, +3 16, +4 length (S-F016's "length object" is this object), **+8 =
    PatternData+0x2c → 16 track pointers**, each a separate malloc'd array of 64 records. Record = **tracks[t] + 152·s** (collect
    0x193a64–70, setter 0x19c198–a8, slot 77 0x19c5a4–b0, FX reader 0x196e20–3c, builders 0x19d2fc / 0x19bcdc).
  - Serialised `Steps` = 155,648 B = 16 × 64 × 152 raw records, **track-major: offset (t·64 + s)·152** (save 0x35dae0 loop
    0x35db24–0x35db5c, load 0x35606c in the same order; identical in 1.50). **The 1.50 reference notes' (unpublished) "step-major step·2432 + track·152" is
    wrong**; in the real project 2,780 programmed records fit only track-major, 0 only step-major. Consequence: per-step labels
    produced with the 1.50 reference workspace's `tools/prjdiff.py` (STEP_STRIDE 2432; not published) have (step, track) swapped — re-decode before citing.
  - Project-version readers: v3 0x354f7c reads 152 B (= the record, header included); v2 0x35518c reads 0xb8, v1 0x355324 reads 0x70
    (sizes `confirmed`, slot mapping not examined).
  - No code enforces header (+0, +4) = matrix position (readers/writers address by (t, s) arguments; copy and load copy the header
    verbatim). `likely`: they are equal in practice — the realtime recording path builds the record with header step = quantised
    step and stores it at (header track, that step) (@0x190674 / slot 74 @0x19068c), and all 2,820 unedited programmed records of
    the real project agree.
- **S-F036** — ParamIndex slot meaning depends on the track type (ITrack vt+0x40). `confirmed` (cycle 008; worker S1 73 assertions
  + E1 3,000 real-dispatcher cases, `harness/H008_paramlocks.py --out harness/out/H008`, report sha256 `e06f5ca4…5445`; critic
  re-run identical, seed 77 4,000 + 4,000 cases 0 mismatches, own differential probe on 0x199ae0).
  - Dispatcher 0x199ae0 gating: type 0 → PlayerParameterManager (PPM) float block 5/6/7 and int block 0–4 plus its trigger;
    every type → LFO 8 (float) and 9 (int) then the LFO trigger; type ≠ 2 → FX managers, TrackUnit trigger, then 13/14/15;
    type 2 (MIDI) → MidiTrackOutputFormatter 0x85, 0x87, 0x8d–0x96, 0x80–0x84, then its trigger.
  - MIDI ordinals **0x80 + k read slot k raw** (getOnlyIndex 0x3533bc uses `idx & 0x7f`; no companion split, no 5–8 exclusion).
  - Receivers (constructTrack stores @0x1bbcc8–0x1bbce8 / 0x1bb21c, vptr RTTI): +0x44[t] = +0x84[t] = PPM (new 0x2d8, ctor 0x15bea0,
    vt 0x84970c; s3 0x1565f8, s4 0x156f48, s5 0x156624); +0x144[t] = LfoProcessor+0x90 (vt 0x845440; s2 0x131634, s4 0x131730,
    s5 0x131758); +0x184[t] = TrackUnit+0xa0 (vt 0x864f80; s2 0x1c7a60, s4 0x1c8320 → 0x1c8328); +0x1c4/+0x204/+0x244[t] = one
    MidiTrackOutputFormatter (new 0x450, ctor 0x14d25c, vt 0x848674; s2 0x14bdf4, s4 0x14be70).
  - Method: direct-call scan of all lock readers/writers + word-by-word `sbfx #8,#22` sweep (66 sites, all in the StepData cluster)
    + critic scans (0 ARM `blx #imm`, 0 other inline value22 forms, indirect ISE/primary vtable calls with constant idx: no 16–22,
    0x85, 0x87, 0x8d–0x96). The only *playback* reader of 13/14/15 is the dispatcher; the mixer/step-edit UI also reads/writes them
    through ISE 16/11/25 (e.g. MixerViewController::didChangeEncoderValue 0x26b8d4 → 0x2f3d94).
- **S-F037** — Sample-track (type 0) lock meanings and receiver-layer value laws, bit-exact. `confirmed` (cycle 008; E1 dispatcher
  → receivers 3,000 cases and E2 real PPM 0x15f5cc + 0x15edec → 17 intercepted PlayerUnit setters 3,000 cases, 0 mismatches vs
  `tools/seq/paramlocks.py`; ALT swaps disagree; critic re-run + 8,000 more cases).
  - 0 **pitch, cents**: PPM +0x48 → FULL PlayerUnit 0x1648c4 (+0x170), HALF/PARAM 0x1648d4 (clamp ±2400, ±1200 in mode 2); empty →
    PlaybackData `pitchCent` +0x34 (FULL only).
  - 1 **sample start**, 2 **loop start**, 3 **length** (samples; companion split ×1,411,200 into 16/17/18, S-F033): stored
    min(v, PPM+0x74 sample length); start → max(v, 0) → 0x16556c; loop = start if end < 128 else min(v, end − 128) → 0x1658e0;
    end = min(start + len, +0x74) → 0x1656a0; empty → `startSample` +0x24 / `loopStartSample` +0x28 / `lengthSample` +0x2c.
  - 4 **amp volume index** (AmpEnvelopeData `volumeIndex` +0x40 fallback): sent and flagged even when empty; value used iff ≠
    −32768 → PlayerUnit 0x1642a4 (+0x19c). The setter name is a worker label; "velocity" meaning is `guess`.
  - 5/6/7 **amp attack / hold / release** (norm 0…1): AsFloat verbatim (f32) → PlayerUnit::setAttackIndex_proc 0x163a84 /
    setHoldIndex_proc 0x163ce4 / setReleaseIndex_proc 0x163f44 (assert text); empty → f32(`attackNorm`/`holdNorm`/`releaseNorm`)
    on FULL, or on types 9/11 when `bRetriggerMode` +0x46.
  - 8 **LFO speed** (norm, LFO s5 → +0xf0), 9 **LFO depth** (raw int, LFO s4 → +0xf4), on every track type
    (ModelInterface::getLfoSpeed 0x309cfc / setLfoSpeed assert text). Downstream lock-block → active block → speed remap 0x134fc4
    is `likely` (not emulated).
  - 13 **track volume (fader)**, 14 **pan**, 15 **send level** (types ≠ 2): TrackUnit structs +0x120 / +0x11c / +0x124, alt =
    clamp(v, 0, 127) / clamp(v, −64, 64) / clamp(v, 0, 127), useAlt = 1 (stages per E-F095/E-F097/E-F099/E-F100; clamp bounds from
    the real struct ctor 0x1c3b70).
  - Empty slot (−32768): no receiver call for every index except 4. The PPM trigger only latches (+0x2c0/+0x2c4/+0x2c8, PlayerUnit
    +0x149); PlayerUnit render 0x167c00 applies it via 0x15f5cc. Domain: PPM+0x7c = 0 (time-stretch modes 1/2 not tested).
  - 10 nudge (S-F012/S-F021) and 11/12 retrigger count/speed (S-F020, E-F196) are Sequencer-internal on every type.
  - Track types 1 and 3 behave as "≠ 2, ≠ 0" (13/14/15, 8/9, no PPM); their names are not established ("thru" is `guess`).
- **S-F038** — MIDI-track (type 2) lock meanings at the formatter, bit-exact. `confirmed` (cycle 008; E1 incl. the real default
  loader 0x14d9a4; critic descriptor names).
  - 0x80 note 1 → +0xa4 = v + SequencerData `transpose` +0x34; 0x81–0x83 notes 2–4 → +0xa8/+0xac/+0xb0 raw; 0x84 velocity →
    +0xb4 (low byte); 0x85 / 0x87 pitch bend / aftertouch → +0xe8 / +0xec (INT_MAX unless gate +0x1bc / +0x1c0; defaults MidiCc1Data
    `pitchBendValue` +0x24 / `afterTouchValue` +0x28).
  - **0x8d–0x90 = MidiCc1Data param3–6** values (+0xf0…+0xfc, gates +0x1c4…; CC numbers `param3..6CcNo` +0x3c…+0x48), **0x91–0x96 =
    MidiCc2Data param1–6** (+0x100…+0x114, CcNo +0x3c…+0x50) — by firmware property names.
  - 0x86 (slot 6) = **note length**, read by Sequencer processBlock 0x191bd4 into the note-off record (converter 0x34e1f8) and slot 68
    0x1923e0; its law is not emulated (S-H015). The formatter ignores 0x88–0x8c (jump-table cases 6, 8–12 exit); slots 8–12 keep
    their all-track meaning.
- **S-F039** — Slots 16–22 on sample tracks. `confirmed` (cycle 008; scans S-F036; critic differential probe on the real dispatcher:
  locks in 19–22 changed receiver bytes in 0 of 456 cases on types 0/1/3 and 144 of 144 on type 2).
  - 16/17/18 are the companions of 1/2/3 (S-F033). 19–22 drive **no parameter** on types ≠ 2 (on MIDI tracks those slots are CC2
    params 3–6). Slot 22 is also the target of FX idx 56 (S-F034), so such a lock would read as CC2 param 6 on a MIDI track (`guess`
    reachability).
  - Their only reader is Sequencer slot 104 0x19ee90 (= ISE 33), which tests every slot for presence (types ≠ 2: slots 1–3, 5–7,
    13–22; type 2: all but 4 and 8–12, slot 0 range-checked 36…84) and returns 1 if any programmed step has such a lock, 0 when the
    two type arguments are equal or 0↔1. Code `confirmed`; role "changing the track type would drop these locks" `likely`.
- **S-F040** — idx 8 range mismatch (S-F033) is not hit by the step editor. `confirmed` (cycle 008; static, worker + critic).
  - setAsIndex 0x351964 callers = {0x1901b8, 0x19cbac (Sequencer slot 84 = ISE 13)}; all four 0x1901b8 sites pass idx 6. No
    constant-idx-8 call reaches ISE 13 / primary 84 or ISE 18 / primary 89 (getAsIndex wrapper 0x196f50); the only constant-8
    accesses are AsFloat ISE 12/17 @0x30a264 (setLfoSpeed) / @0x309fec (getLfoSpeed).
  - So idx 8 is stored as a normalised float; getLfoSpeed 0x309cfc picks range (0, 128) via 0x34ccb0 when LFO sync is off, (0, 12)
    via 0x34cd70 when on — the meaning follows the current sync setting. Consequence round(i/127·11) for a free index read while
    synced, and unreachability from variable-idx ISE 13 callers, are `likely`.
- **S-F041** — Trigger-type consumers and the tests they apply. `confirmed` (cycle 009; worker `harness/H009_trigger_types.py --out
  harness/out/H009` S1 71 instruction assertions + flow-sensitive taint of the type value + whole-.text scans, report sha256
  `4352191d…886b`; critic re-run identical, own disassembly of every consumer, seed 77 re-run).
  - The step type (StepData+8) is loaded on the step path only at 0x1903dc, 0x190b9c (setRealTimeSequenceData 0x1901b8), 0x190e88
    (slot 109), 0x194140 (processStep 0x19412c) and 0x199b00 (dispatcher 0x199ae0); collect and stepTime never read it. The StepData
    cluster only copies, compares for equality (isSameTrigger) or masks (checkValidity) it.
  - Tests per consumer: dispatcher — none (passes the type to every receiver; FX managers get 8 when muted); processStep —
    `t == 0` and bit 4 (`ubfx #2,#1`); PPM apply 0x15f5cc — `t == 0`, bit 8, bit 4, bit 1; LFO s2 0x13163c — bit 2 as a gate, then
    `== 15` / `== 11`; MidiTrackOutputFormatter s2 0x14bdf4 — `== 0`, `== 15`; InsertFxParameterManager s2 0x1263f4 — `== 11 || == 15`;
    TrackUnit s2 0x1c7a68 — never read; setRealTimeSequenceData — `== 0`, `== 8` (2×); slot 109 — `== 15`.
  - So the type is **not a clean bit-flag set**: the PPM and processStep read bits, the LFO / FX managers / MIDI formatter test
    equality. No 1.60 code compares the type with 9, 10 or 12 (immediate-operand compares and jump tables; a register-held
    constant or computed call would escape the scan, `likely` absent).
- **S-F042** — Trigger-type producers: only 15, 8 and 0 are produced by 1.60 code. `confirmed` for direct calls, the vtable/thunk
  references and the IStepSequenceEditor census (cycle 009; worker SC2 + critic independent scans).
  - StepData(type) ctor 0x350600: all 125 `bl` sites resolved — 15 (pads/MIDI realtime hits 0x16b768, recording, defaults), 8
    (RealtimeTriggerHandler resetParameters 0x16b030 and holdParameters 0x16c1a0 / 0x16c524), 0 (stopSound 0x16bbd4 @0x16bdac;
    processBlock's static StepData(0) @0x1920a4 used for MIDI-track note-off @0x191ca0; an unused local in stop slot 0x198558).
  - Retrigger repeats are dispatched as **type 15** (`mov ip,#0xf` @0x191554 in processBlock), whatever the source step's type.
    Mute substitutes 8 for the FX managers only (E-F194).
  - Slot 80 0x19bfc4 = `Sequencer::setStepSequenceDataTriggerType(int,int,TriggerType)` (task RTTI string 0x860298) is the only
    store of a type into the matrix; it is referenced only by the primary vtable (slot 80) and thunk 0x19bfbc (ISE vtable 0x85e74c
    entry 9, +0x24); the only vt+0x140 call is its own task run @0x19a714; at all 99 IStepSequenceEditor fetch sites the pointer is
    used for 17 offsets, none +0x24/+0x28/+0x8, and never escapes to memory. The v1/v2/v3 file readers copy the header verbatim.
  - So **types 9, 10, 11 and 12 reach playback only from stored step data** (project files; checkValidity keeps them). One
    accessor (ViewDispatcher `[this+0x98]+0x84`) was not followed (S-H034, deferred, `likely` unrelated).
- **S-F043** — Per-type behaviour at the receiver layer, bit-exact; meanings. `confirmed` at the receiver layer (cycle 009; E1 real
  dispatcher + real PPM/LFO/TrackUnit/MIDI-formatter/FX-manager slot 2, 2,800 cases; E2 real PPM apply 0x15f5cc + 0x15edec, 2,100
  cases; E3 real processStep on a real Sequencer, 1,400 cases; all 0 mismatches vs `tools/seq/trigtypes.py`; E4 real
  processBlock; E5 real-code differential; critic seed 77 another 6,300 cases, 0 mismatches). Names `likely` / `guess` as marked.
  - **15 FULL** (`likely`): PPM voice start (sample start/end/loop, pitchStart, voiceStart 0x1637c8, amp trigger 0x1641a4(off, 1));
    LFO retrigger in both trigger-on modes and +0x14c = 1; FX managers trigger (Ducker, E-F197); MIDI note; starts a retrigger record.
  - **11 HALF** (`likely`): locks; with AmpEnvelopeData `bRetriggerMode` an envelope-only amp trigger 0x1641a4(off, 0) with default
    envelope values; LFO retrigger only in "Full & Half Trigger" mode; FX managers trigger; no MIDI note; re-arms a running retrigger count.
  - **8 PARAM** (`likely`): locks only (pitch as pitchChange); no LFO/FX trigger; no MIDI note; re-arms a running count.
  - **0 RELEASE / note-off** (`likely` for the name; E-F194's "no trigger" **corrected**): PPM → PlayerUnit 0x16392c(off, 1)
    (+0x1a4 = 1, render enters envelope release from attack/hold, static); MIDI formatter +0x92 = 1 note-off request; clears the
    track's retrigger record `+0x290+0x18t`; no LFO/FX trigger. setRealTimeSequenceData accepts a release only on MIDI tracks or
    when ITrack vt+0x38 == 1.
  - **12** (name `guess`): = 15 at the PPM and processStep (voice start; starts a retrigger whose repeats are 15), but no LFO
    retrigger, no FX trigger, no MIDI note.
  - **9** (name `guess`): = 11 at the PPM (envelope-only retrigger with bRetriggerMode), = 8 everywhere else.
  - **10**: **identical to 8 at every playback consumer** (E5: 0 differences in 700 cases). Only the UI helpers and the never-reached
    `== 8` tests in setRealTimeSequenceData distinguish them.
  - UI: colour 0x3115c4 / LED mask 0x31166c / edit index 0x2fb874 map 15/11/8 → distinct values and show 0/9/10/12 as an empty step
    (colour/LED) or as FULL (edit index).
  - Not emulated (static only): PlayerUnit render use of release/voiceStart/ampTrigger (S-H011), LFO use of +0x118/+0x120/+0x14c,
    formatter use of +0x92/+0x94 (S-H015), PPM modes 1/2 (S-H033), processStep's playing-path record time (S-H013).
- **S-F044** — Scene / pattern data model and the 17-slot containers. `confirmed` (cycle 010; worker `harness/H010_pattern_scene.py`
  S1 static checks (93 instruction assertions) + descriptor census, report sha256 `a72340a7…e6e7`; critic re-run identical and own
  capstone reads of 0x182e20 / 0x186d48).
  - Counts (AudioSystem config at sys+0x204, built @0x5713fc): +8 numberOfScenes 16, +0xc tracks 16, +0x10 numberOfPatternsPerScene
    16, +0x18 999 (sections), +0x1c/+0x20/+0x24 step count min/default/max 4/16/64. Switcher asserts against +8 / +0x10.
  - Selection cells are ProjectData properties: `sceneIndex` int **PD+0x64**, `patternIndex` int **PD+0x68** (SPM ctor 0x18a144
    stores &PD+0x64 / &PD+0x68 at SPM+0x90/+0x94; the Sequencer's `[+0xb4]+0x68` of S-F003 is PD.patternIndex).
  - **Scenes own patterns:** ScenePatternDataSet (ctor 0x183504) has an array of 16 `SceneSwitchable<PatternData>` (0xb8 B, vptr
    0x859c60) indexed by patternIndex; each has +8 = the scene cell (PD+0x64), +0xc+4s = scene s's pattern, +0x50+4s = slot map.
    getStepMatrix 0x182e20 = obj[pattern] → slot = map[scene] → PatternData → +0x24. So the playing pattern is
    **scenes[sceneIndex].patterns[patternIndex]** (16 × 16 = 256 PatternData), and every per-track SwitchableObject (Track, Playback,
    AmpEnvelope, Slice, Scale, Sequencer, Lfo, MidiTrack, Effect, Routing, …) takes the scene cell: a scene selects all per-track
    data **and** its own set of 16 patterns; a scene is not a pattern index.
  - **17 slots** = 16 scenes + 1 dummy (slot 16, from an extra SceneData built first at set+0x1c); `setToReferToDummy(on, i)`
    0x186d48: on → map[i] = 16, off → map[i] = i. Purpose of the dummy: `guess` (S-H036).
  - SceneData properties: `colourIndex` int +0x24 (reset → −1), `name` juce::String +0x28, `bpm` double +0x30 (S-F031). PatternData has
    no property descriptor (only the `Steps` blob, S-F035, and length +0x28, S-F016). **Correction to S-F016 / functions.md (published as symbols/seq-functions-1.60.csv):** 0x35de70 is
    the SceneData content init that builds the per-track objects and 16 PatternData inline (new 0x4c @0x35dfb0, vptr 0x8b2b10, step
    matrix 0x353bc4 @0x35e068), not a "PatternData_ctor" (`likely`→`confirmed` by the asserted stores; critic did not trace the whole
    body); S-F016's PatternData +0x24/+0x28/+0x2c facts are unchanged.
  - ProjectData: `bPlayArrangement` u8 +0x45, `patternQuantizeUnit` Fraction<u16> +0x58/+0x5a, `padQuantizeUnit` +0x5c/+0x5e,
    `sceneIndex` +0x64, `patternIndex` +0x68.
- **S-F045** — ArrangementData and the section record. `confirmed` code (cycle 010; worker static + E2; critic re-read).
  - ArrangementData (vt 0x8b2ba0): property `length` int +0x2c = number of sections (reset 0x35f07c → 0); nonAuto `Sections` blob
    (load 0x357244) → record array +0x24 (capacity +0x28). SS+0xac = PD+0x7c list of ArrangementData, SS+0xb0 selects one (how many
    exist: not established).
  - Record **8 B: u8 scene, u8 pattern, u8 repeat, u8 pad, f32 bpm** (writer insertSectionSequence 0x18cdfc: repeat 0 stored as 1,
    bpm = tenths/10 if > 0 else 0.0, shifts later records, refused while bPlayArrangement and playing; reader selectSection 0x18e9e0).
  - UI ranges (ParameterSpec **range assertions**, not data-path clamps): kArrngLength 0…999 (`cmp #0x3e8` @0x34958c),
    kArrngRepeatCnt 1…32 default 1 (@0x3496a4), scene 0…15, bpm tenths (600, 2201) → 60.0…220.0. Whether the `Sections` load clamps
    length/repeat is not shown (S-H035).
- **S-F046** — Scene/pattern switch path and the quantise rule. `confirmed` (cycle 010; worker E1 real switcher + Synchronizer + SPM
  processBlock + PHM + Sequencer in the real chain order, 272 requests (244 queued), 848,760 blocks, 14,346 dispatches bit-exact vs
  `tools/seq/pattern_switch.py`; critic re-run identical sha and instruction-level re-read of 0x18c1cc / 0x18c058 / 0x6cb20).
  - Request: ScenePatternSwitcher slot 9 `switchSceneAndPattern(s, p, bool q)` 0x18bd94 (slots 7/8 switchScene / switchPattern fill
    the other index from its cell). Off the switcher's thread → re-posted as an AsyncTask. q = 0 → immediate switchSync; q = 1 →
    pending +0x14/+0x18 = (s, p) (−1 → current cell).
  - Release: SPM processBlock 0x189384 → pollPending 0x18c058 every block: release if Synchronizer disabled (+0x10 = 0), or transport
    not playing (+8 = 0), or unit index 4, or latch +9 set; latch cleared every poll. Released → slot 10 → **switchSync 0x18bbb8**:
    writes PD+0x64 / PD+0x68, notifies listeners (scene-changed vt+0xc or same-scene vt+0x14; Sequencer slots 0x196320/0x196340 set
    +0x238 when (scene, pattern) differ), pending = (−1, −1).
  - Quantise: `patternQuantizeUnit` PD+0x58, values = table 0xf62068 (static init 0x6cb20) index 0…4 = (1,4) (1,1) (4,1) (16,1) (0,1)
    beats → 1/16, beat, bar, pattern, off (names `likely`); **default index 3 = pattern** (0x34e9f0); setter switcher slot 4 0x18af0c.
    The latch is set by Synchronizer slot 2 0x18c1cc, called by PHM 0x1a7498 when head 0 crosses into a new 16th, with i =
    trunc(4·pos) of the **wrapped (pattern-relative)** position: 1/16 → any i; beat → i ≡ 0 mod 4; bar → i ≡ 0 mod 16; pattern →
    i = 0; off → always.
  - **Rule:** a request queued before block q is executed in the first block b ≥ q in which the transport is stopped, or the unit is
    off, or head 0 crosses a qualifying 16th; the crossing, release and cell write all happen inside block b before the Sequencer runs
    (chain CM → PHM → SS → SPM → Sequencer, S-F007). Beats/bars count from the pattern start; for patterns ≤ 16 steps bar ≡ pattern.
    Alternatives "position continues", "setting ignored", "release one block later", "bar = pattern" each mismatch every session
    where they differ (E3).
  - A switch never lands mid-step in the sense that it is always released at a 16th-boundary block (or the next block when
    unquantised/off/stopped). Incidental, `likely` (static): a section advance (selectSection → switchSync) discards a queued user request.
- **S-F047** — Play position at a switch; double step 0. `confirmed` (cycle 010 E1/E2, 232 playing cases; critic re-read of
  0x191334 → 0x1917b4–0x1917cc and 0x191708; missing rig listeners identified as LiveSampling (sys+0x5a0+0x84, both slots `bx lr`,
  `confirmed`) and prj::UndoManager (sys+0x614+8, async undo message only, `likely`), neither can change the result).
  - In the switch block the Sequencer sets PHM head-0 length to the new N·0.25 (@0x191314) and, from +0x238, calls PHM s4
    setEnd(0, 0.0) (@0x1917cc); collect uses the switch window ({i−1, i, 0} / {i, 0, 1}) and the in-block test still uses the old
    +0x230 length. **The next block starts at head 0.0** (232/232): the new pattern restarts from step 0; it does not continue at the
    old position.
  - No old-pattern step is dispatched in the switch block (0/232); steps of the old pattern at the boundary are dropped. If the switch
    block is not the old loop-end block, new step 0 is dispatched once at offset 0 of block b+1 (= 64 − boundary offset samples late).
    If it straddles the old loop end (always for "pattern" and section advances), **step 0 is dispatched twice**: at the wrap offset
    in block b and at offset 0 of block b+1 (115/232; unit 3 56/56, unit 2 45/56, unit 1 11/40, unit 0 3/40, unit 4 0/40). Audibility
    is S-H011 (`likely` two hits; both reach the dispatcher 0x199ae0).
  - Unquantised request: cells written at the call, head reset in the next block, new step 0 at offset 0 of the block after (28/28).
- **S-F048** — Arrangement advance. `confirmed` (cycle 010; worker E2: 3 section lists × 2 tempos, 79,495 blocks, 94 selectSection
  events, 1,770 dispatches bit-exact vs the model; critic instruction-level read of 0x18ed5c with one wording correction).
  - SectionSequencer onStep16 0x18ed5c (on the PHM step-listener list) counts only **i = 0 (pattern loop wrap) while playing**, and
    only with bPlayArrangement on. Non-last section: decrement the u8 repeat counter SS+0xc0 (loaded from the record by
    selectSection); a deferred jump SS+0xbc ≥ 0 (setCurrentSectionIndex 0x18eb90) is taken at that wrap at once; else counter 0 →
    selectSection(cur + 1). **Last section:** decrement; return while ≠ 0; then the deferred jump if any, else stop (transport slot 4
    0x1983a8 → stop body 0x198558), whose transport event sets SS+0xb4 = 0 and selectSection(0) (@0x18f0c0).
  - So a section lasts **repeat × its pattern's length**; the end of the arrangement **stops** and re-selects section 0 (no loop).
    selectSection switches immediately (slot 10), so a section change has the S-F047 head reset and double step 0.
  - Transport start with arrangement on selects the current (or pending +0xb4) section at once (emulated). One-time quirk: static
    0xb78e68 (initial −1, written only by 0x18ed5c) makes the first i = 0 notification after boot not count unless a non-zero one came
    first (code `confirmed`, device relevance `guess`). Section count 0 stops at once (static only).
- **S-F049** — Player chain from the PPM latch to the track output. `confirmed` (cycle 011; worker `harness/H011_voice_trigger.py
  --out harness/out/H011` S1 91 instruction assertions, report json sha256 `3ccba644…c0b4`; critic rounds 1–2 own capstone reads of
  0x1565f8, 0x166338, 0x167c00–0x167f74, 0x167924, 0x167710, 0xc84e8, 0xc97dc, 0xc9bc0–0xc9c3c; re-run identical hash).
  - TrackUnit::processBlock 0x1ca58c @0x1ca800–0x1ca824 calls PlayerUnit (TrackUnit +0xcc; RTTI `10PlayerUnit` vt 0x84a788, ctor
    0x162f10, new 0x1f0; slot 3 prepareToPlay 0x166338, slot 5 render 0x167c00) on the TrackUnit main buffer (+0x43c).
  - Render 0x167c00: if PU+0x149 (set by PPM s3 0x1565f8) → PPM apply 0x15f5cc @0x167e70, clear +0x149; clear +0x188; **early
    return @0x167ea4** when +0x94 = 0 (no voice) and +0x1bc, +0x1b0, +0x154 are all −1 (no voice render, no Amplifier, no output
    write); else voice render 0x167710 then Amplifier render 0x167924, copied to ch0/ch1 (overwrite).
  - Trigger procs (Task RTTI names): 0x1637c8 `trigger_PUnit` (+0x14c = 1, +0x150 = o), 0x1641a4 `triggerAmp_PUnit(int,bool)`
    (+0x188 = 1, +0x18c = o, +0x1a0 = full), 0x16392c `stop_PUnit(int,bool)` (+0x1a4, +0x1ac = o); o clamped to 0 ≤ o < block size.
  - One voice per track (one PlayerUnit, one TimeStretch, one Amplifier); a new voice never overlaps the old one.
  - Amplifier (RTTI `9Amplifier`, ctor 0xc84e8, process 0xc9068): states 0 idle, 1 attack (linear), 2 hold, 3 release (linear,
    ≥ 44 frames), 4 close (linear fade g −= g0/44 per frame for 44 frames). +0x130 = **44** is a ctor literal (0x2c @0xc860c), not
    changed by prepareToPlay; PlayerUnit prepareToPlay asserts fs = 44100; block sizes 32…512 all give 44.
- **S-F050** — Voice onset law: a FULL step is heard 44 samples after its dispatched offset. `confirmed` in the domain below (cycle
  011 E1 480 cases, E4 144 cases through the real reader 0xbfa28 / BufferedAudioSource 0xbfbe8 / converter 0xbc290, all raw output
  bits 0 mismatches vs `tools/seq/voice_trigger.py`; critic 60 more real-read-path schedules; 5 alternatives refuted).
  - FULL (15, 12) at offset o: Amplifier close c9bc0(o); iCloseSample = c9c10 = **o + 44** (PU+0x154 voice, PU+0x18c Amplifier);
    the old voice fades over 44 frames from o and the new voice starts at o + 44 (block b if o ≤ 19, else index o − 20 of b+1),
    fresh attack, whether or not a voice was sounding. **If the Amplifier is already closing** (state 4), iCloseSample = 44 from the
    block start for any o (a FULL at 50/60 starts at 44, before its own offset).
  - The new voice's first frame is sample **start + 1** (starts 0, 5, 37, 1000; the reader maps start → slot 0, so the +1 is in the
    Scratch time-stretch engine — exact instruction `likely`).
  - HALF (11) / 9: with AmpEnvelopeData `bRetriggerMode`, an Amplifier-only retrigger at o, sample position kept (attack index 0:
    back to hold, inaudible; attack index > 0: close at o, attack from o + 44); without it, or on a track with no voice (early
    return, S-F049), **no effect** (= 8 / 10).
  - RELEASE (0): release from o only if the Amplifier is in attack or hold (c9be4); while closing it is **dropped**; on an idle track
    nothing.
  - End to end (E3: real Sequencer processBlock → dispatcher 0x199ae0 → real PPM + PlayerUnit, 120 steps at 220 and 157.3 BPM): a
    step dispatched at (block b, offset o) is heard at sample 64·b + o + 44 (≈ 1.0 ms late at every tempo).
  - Domain: pitch 0 (Scratch engine), loop off, PPM mode 0, infinite hold, linear curves, no LFO/lock-4 volume, sample end never
    reached, no scene crossfade (PU +0x1b4/+0x1bc), stop mode 2 not run. Synthetic paged sample store laid out by hand (critic: the
    real read has no data-offset field; loader 0xc021c fills from frame 0).
- **S-F051** — Several triggers on one track. `confirmed` (cycle 011 E2 112 cases, E2x 320 random schedules seeds 77/78, E5 128
  closing-law cases; critic 600 random schedules on 4 seeds + 10 edge cases; all 0 mismatches).
  - **Last dispatch in a block wins**: PPM s3 0x1565f8 overwrites the single latch +0x2c0/+0x2c4/+0x2c8 unconditionally and the render
    applies it once (e.g. FULL@10 + FULL@40 → one voice at b+1 index 20; FULL@5 + HALF@30 → no voice start).
  - S-F047 double step 0 (FULL at wrap offset o in block b, FULL at 0 in b+1): **two onsets iff o ≤ 19** ((b, o + 44) and (b+1, 44));
    for o ≥ 20 the first iCloseSample is overwritten and the only onset is (b+1, 44). For o ≥ 21 the second close restarts the
    44-frame count without recomputing the step, so the old voice's gain runs below zero to (o − 64)/44 (o = 30: +0.2045 → −0.7727).
    Audibility on the device is `guess`. **Unit (2026-12-16, S-F063):** the o ≤ 19 case is measurable as a quiet early
    copy of the sample start (its position does not match the model); o ≥ 21 not yet exercised.
  - Offset 63: onset at b+1 index 43.

### Physical unit: parameter locks and MIDI clock / transport (2026-12-16)

Page: [locks-and-midi-clock.md](../../docs/sequencer/locks-and-midi-clock.md). These tests were run on the owner's 1.60 unit, which was
reached over netdbg (read-only memory reads) and the DIN MIDI ports, through a USB MIDI interface. Nothing was written to the unit.

- **S-F052** — A lock lasts until the next programmed step on its track, never just to the next step boundary. `confirmed`, from the code and a physical unit.
  - **Code:** the collector `0x19386c` skips steps that aren't programmed (`StepData_isProgrammed` `0x351128`), and the dispatcher `0x199ae0`
    has the single caller `0x194198`.
  - **Code:** lock setters check `isStepProgrammed` `0x19c560`.
  - **Code:** retrigger repeats copy the step record, locks included (`0x19151c`–`0x19156c`).
  - **Unit, L1 A:** a volume lock of 25 on step 1 of a 1-bar pattern held through steps 1–8, and step 9 (programmed, no lock) went back to 100.
  - **Unit, L1 B:** with only step 1 programmed it stayed at 25 every loop.
- **S-F053** — What ends a lock, for each receiver (player, TrackUnit 13–15, LFO, insert FX, MIDI formatter). `likely`:
  - from the emulation of the receiver code, which has not been reviewed;
  - the TrackUnit volume row is also shown on the unit (S-F052).
  - Previously S-H012.
- **S-F054** — Following incoming MIDI clock. `confirmed`, from the code and a physical unit, on DIN MIDI.
  - **F8:** the steps follow the ticks immediately.
  - **FA:** play starts on the first F8, at step 1 or at an SPP received while stopped (M3a: step 9).
  - **FB:** resumes from the paused position or the stored SPP.
  - **FC:** pause.
  - **F2:** stored only while stopped, ignored while playing (M3b).
  - **Dropout:** no timeout; the position freezes and then carries on (3 s).
  - Handlers: `0x142900`, `0x142c80`, `0x142d04`, `0x142d80`, `0x1428ac`.
- **S-F055** — The tempo value under MIDI clock. `confirmed`, from the code and a physical unit, read from memory and on screen.
  - **Measurement:** per 24 ticks, 60000 / Δms, clamped to 60–220. The first measurement after FA/FB comes after 6 ticks.
  - **Smoothing:** a ring of up to 32 values, ±1 BPM.
  - **Jumps:** after 120 → 200 and 200 → 120 it is correct on the 2nd beat, then varies ±0.2 and settles over about 6 beats.
  - **The first measurement after FA/FB is sometimes wrong:**
    - seen as 134.3, 159.6 and 220.0 on a steady 120;
    - it lasts one beat;
    - the owner saw 159 on screen;
    - once it stayed at 220 for about 27 s, until a clock dropout.
  - Why it happens is `guess`.
- **S-F056** — Sending MIDI clock under INTERNAL. `confirmed`, from a physical unit; code `0x1a77ec`, `0x18eea0`.
  - **PLAY:** sends FA, with no SPP; the clock starts with it.
  - **Panel STOP:** sends FC and CC 123 on every channel, and rewinds, so the next PLAY sends FA again from step 1.
    *Corrected 2026-12-16 (S-F058):* the CC 123 messages go to channels 1–14 and then 2 and 1, not to all 16 channels.
  - **While stopped:** no clock.
  - **Accuracy at 120:** 48.0 ticks/s, 120.03 BPM measured from the steps.
  - **Echo:** a received SPP is sent straight back out.
  - Single-tick jitter was not measured.

### Physical unit: MIDI notes in and out, voice hand-over, pattern switch (2026-12-16, third session)

Same unit and firmware (1.60), a third session the same day. The panel was driven with the RAM-only synthetic input
([input-injection.md](../../docs/input-injection.md)), MIDI went through the DIN ports and a USB MIDI interface, and output 1 was
recorded through a USB audio interface at 44.1 kHz. Every setting that was changed was set back and checked on the screen, and
nothing was saved. The machine settings file was checked before and after every step and did not change. Scope
`physical-unit`: none of this was reviewed by the loop's critic. Recordings, logs and screen grabs are not published.

- **S-F057** — MIDI note output from MIDI tracks: pad hits and sequenced steps. `confirmed` (physical-unit) for what is listed;
  part of S-H015.
  - **Setup:** two MIDI-type tracks, one sending on channel 1 and one on channel 2 (their tiles read "MIDI CH.1" / "MIDI CH.2").
    INTERNAL sync, 120.0 BPM, MIDI OUT CLOCK, START/STOP/CONTINUE, NOTE/CC and SONG POSITION enabled.
  - **Pad hits:** note 60 on the track's channel. The velocity byte was the same for every hit on a track (117 on one, 100
    on the other; 5 notes per track) at three injected pad pressures. The velocity setting of these tracks was not read.
    A fourth, lighter pressure gave no note at all.
  - **Note-off on a pad hit follows the pad release, not the step LENGTH:** presses of a nominal 120 ms gave notes of 143–147 ms
    (n = 4), and 0.7 s holds gave 722.5 and 725.5 ms (n = 2). Two quick hits gave on, off, on, off with no overlap (n = 2).
  - **Note-off is sent as `9n nn 00`.** No `8n` was seen in any capture (several hundred note-offs over three sessions).
  - **Sequenced steps:** a one-step LENGTH gave notes of 124.6–126.3 ms at 120 BPM (n = 30; one 16th is 125 ms; the
    spread is the computer's MIDI timestamps). Two steps gave 248.6–250.0 ms (n = 4). Under external clock at 200 BPM
    (logs of the earlier session) one step was 74–76 ms, so the length follows the clock. Only LENGTH 1 and 2 were seen.
  - **When the same note repeats on the next step** of the same track, the earlier note ended after 62.3–62.5 ms, half a
    step (62.2–63.7 ms over all logs; n = 4 here, and every such case in the earlier session's logs). Whether that is a rule of the formatter or a note-length lock on that one
    step was not separated (S-H040).
  - **Order at one step:** where both tracks had events on the same step, the channel-2 track's event always came before the
    channel-1 track's, whether it was a note-on or a note-off. This does not show whether note-ons go before note-offs in
    general.
- **S-F058** — Panel STOP sends CC 123 on channels 1–14, then 2 and 1 (`likely` one per track, on that track's channel).
  `confirmed` for the bytes (physical-unit), per-track reading `likely`. Corrects "every channel" in S-F056.
  - Panel STOP (INTERNAL sync) sent `FC` and CC 123 value 0 on channels 1–14 in order, then again on channel 2 and
    channel 1. Channels 15 and 16 got none. One capture in this session, where `FC` came first.
  - In the earlier session's logs the same 16 CC 123 messages follow both panel STOPs (M5). The `FC` is not always first:
    at the second STOP it came between channel 11 and channel 12.
  - After a received FC under DIN sync (M1), the response held three runs of the same 16 messages with note-offs between
    them, and then CC 120 (All Sound Off) on channels 1–13. Under DIN sync, CC 123 is therefore not the only message.
  - This is one message per track if tracks 1–14 use channels 1–14 (the default) and the two MIDI tracks use channels 2
    and 1. The receive channels of tracks 1–14 were not read on the screen.
- **S-F059** — Incoming notes on DIN MIDI (project MIDI IN NOTE/CC enabled). `confirmed` (physical-unit) unless marked; part of S-H017.
  - **Notes 0–15 (channel 1, velocity 100):** note *n* sounded track *n* + 1 for every sample track whose tile showed a loaded
    sample (notes 0, 1, 2, 3 and 8). Notes for tracks with no sample, for a track drawn dimmed on HOME (`likely` muted),
    and for the two MIDI tracks gave no sound. The MIDI tracks also sent nothing on MIDI OUT.
  - **Pitched notes on a track's channel** (channel 2 → track 2, track PITCH −24.0, TIME STRETCH OFF), each compared with
    the note-48 waveform:
    - 48 plays the track as it is set.
    - 47, 36 and 24 give exactly the note-48 waveform (fit error below 0.05 %). The pitch stops at −24.
    - 49 is +1.00 semitone.
    - 60 and 72 are higher; the fit gave +11.25 and +23.0 semitones, on a 0.25-semitone grid with a poorer fit than for 49.
    - 23 and 73 give no sound.
    - Rule "track pitch + (note − 48), limited to −24…+24": `likely` only at and below +1 semitone (the −24 limit and the
      +1 step). Notes 60 and 72 measured 0.75 and 1.0 semitone below what the rule gives, so the law for large upward
      shifts is open. Note 73 was silent though the rule gives +1, so notes outside 24–72 are ignored (`likely`).
  - **Note-off on a GATE track:** holds of 50, 150, 300 and 600 ms gave sounds lasting 431–434, 536–537, 673–674 and
    802–803 ms (time to 1 % of peak), so the note-off ends the gate. `9n nn 00` and `8n nn 40` gave the same lengths
    within 3 ms (n = 4 each).
  - **Velocity:** on that track, velocities 1, 16, 32, 64, 96 and 127 gave the same peak level within 0.5 dB, with no
    trend. That track's velocity setting was not read, so this does not give the velocity curve.
  - Program Change 0 and 1 on channel 1, sent while stopped, changed nothing on the HOME screen and produced no MIDI output.
- **S-F060** — Incoming CC values, read on the screen. `confirmed` (physical-unit); part of S-H017.
  - **CC 7 → VOLUME, one-to-one:** 0, 64, 71 and 127 showed 0, 64, 71 and 127.
  - **CC 10 → PAN = value − 64,** except 127:
    - 0 → L64, 54 → L10, 64 → C, 65 → R1, 96 → R32, 126 → R62.
    - **127 → R64,** so R63 cannot be reached by CC.
  - **CC 32 → pattern value + 1** (0 → 01, 1 → 02, 2 → 03; channel 1, stopped). The manual's values run 1–16 (see
    [midi-implementation.md](../../docs/midi-implementation.md)), so the unit is one off from that reading.
  - CC 0 was not tried.
  - Every value changed was sent back and checked on the screen.
- **S-F061** — The 44-sample hand-over, measured in the output (S-F050). `confirmed` (physical-unit) for the fade and the start of
  the new voice. Also an input of A-H015.
  - **Method:** pad hits, with the transport stopped, retriggered a one-shot sample track while its sound was still
    playing (10 double hits, 96–203 ms apart as measured). Each recording was compared with a single hit of the same pad.
  - **Fade:** the 10 hits were ranked by old-voice energy before the new hit, and the 7 strongest were kept (cut made after
    looking; the 8th gave a ramp of 26 samples, the last 2 were too weak to fit). For those 7, the output just before the new voice fits the
    old voice times a linear ramp from 1 to 0. The fitted ramp lengths were 43, 44, 45, 47, 44, 45 and 43 samples:
    44.4 ± 1.3.
  - **New voice:** it starts where the ramp ends, −1.3 ± 1.5 samples (n = 7).
  - Agrees with S-F050: the old voice fades over 44 samples from the trigger, and the new voice starts at the trigger + 44.
  - **Not covered:**
    - The absolute 44-sample delay from the dispatch. It needs a timing reference shared with the unit.
    - The "start + 1" first frame.
    - The track's pitch was not read; S-F050's emulated domain is pitch 0.
    - The new voice's peak, and the single reference hits, clipped the recorder input, after the fitted window.
- **S-F062** — Pad hits with the transport stopped land at a fixed offset within the 64-sample block. `confirmed` for the
  hits measured (physical-unit), `likely` for pad hits while stopped in general.
  - **Measured:** the 10 gaps between the two voices of a double pad hit were 4224, 4992, 6080, 6848, 8192, 4800, 5568,
    6335, 7295 and 8960 samples. Every one is a whole number of 64-sample blocks, within 1 sample.
  - **What it means:** the gaps show the same phase within the block, not which offset. A pad hit while stopped is applied at
    a fixed offset in the audio block, unlike sequenced steps, which keep their own offset (S-F050). That fits the offset 0
    for realtime hits while stopped that the effects side found for the Ducker trigger (F195; `likely`).
  - Pad hits while playing, and MIDI-note triggers, were not measured this way.

**S-F047 / S-F051 unit check: inconclusive.**
- **Method:** pattern 01 played, and each bar a CC 32 switched between patterns 01 and 02 (20 switches; both patterns have
  track 2 on step 1). QUANTIZE was 1/16.
- **When the switch happens:** at the next 16th, not at the end of the bar. The SP-16's own MIDI notes for the new pattern
  started on the 16th after the CC arrived.
- **Grid delay:** the new pattern's 16th grid, fitted to the onsets of one track, started 43.8–59.4 samples after the old
  grid's 16th (8 fits of about 3 samples, on segments with a single kick, were dropped as artefacts). That is inside one
  64-sample block, as S-F047's "the next block starts at head 0.0" predicts.
- **Why it is still inconclusive:**
  - The cross-check failed. If the new grid starts on a block boundary, its start mod 64 should be the same for every
    switch. It scattered with an SD of 14 samples (largest deviation about 20), in two drifting clusters about 33
    samples apart.
  - The delays clustered at about 52.5 and 59.3 samples, depending on the switch direction, instead of following the
    offset of each switch.
  - Two measurement limits may explain this. The recorder's clock ran 63 ppm slow against the unit's. Onsets picked from
    the full mix (other tracks on the same steps) can be off by a few samples.
  - Double onsets were not counted.
- **What would settle it:** one sustained track playing alone, and a recording clocked from the unit.

### Physical unit: the double step 0 on a pattern switch (2026-12-16)

Recorded on the owner's 1.60 unit (output 1 into an audio interface; capture list in
[unit-captures-2026-12-16.md](../AE-sample-player/unit-captures-2026-12-16.md)). Patterns 15 and 16 each had only
step 1 programmed on track 10 (a 2.92 s synth sample, OneShot); both were cleared afterwards and the unit set back
to pattern 01. Nothing was saved. Scope `physical-unit`; reviewed once by an independent reader against the
analysis outputs, not by the loop's critic.

- **S-F063** — The S-F047 double step 0 is measurable on the unit as a quiet early copy of the sample start. `confirmed`
  for the lateness and the copy (physical-unit, 8 of 8 switch wraps); the offset o is not settled.
  - **Setup:** 120 BPM, playing, CC 32 on channel 1 every 4 s (two bars) alternating patterns 15/16, 52 s; attacks
    found by template matching with the sample's first frames.
  - **Lateness:** normal wraps put attacks 88,190–88,195 recorder samples apart (one 2 s bar, recorder −68 ppm);
    the 8 wraps that followed a switch measured 88,243–88,244, i.e. **50 ± 1 samples late**. With S-F047's onsets
    (b, o + 44) and (b + 1, 44), 64 − o = 50 gives o ≈ 14, inside the "two onsets" branch (o ≤ 19).
  - **The copy:** switch − normal residual in the 70 samples before the main attack is −44 dBFS (normal wraps −77 to
    −84 dBFS). It correlates 0.946–0.949 (8/8) with the sample's first frames, and starts **61–62 samples** before the
    main attack. The model puts the first onset 64 − o = 50 samples before the second, so the copy's position
    implies o ≈ 2–3 while the lateness implies o ≈ 14. This contradiction is not resolved (`guess`: the attack
    reference of the template match differs between the faded copy and the full voice).
  - **Not tested:** the eight switch wraps had the same lateness, so the o ≥ 21 branch (the old voice's gain run
    below zero, S-F051) was not exercised.
  - **Switches are not held to the bar:** the first CC 32, about 1 s before a bar end, switched mid-bar (attack
    ≈ 87.5 ms after the CC, 49,629 samples after the previous attack); another, arriving just after a downbeat,
    restarted the pattern 5,556 samples (≈ one 16th at 120 BPM) after that downbeat's attack, which shifted the
    alternation by one bar. The HOME screen showed QUANTIZE 1/16; if that is the pattern quantise unit, both agree
    with the 1/16 rule of S-F046.

### Physical unit: scene selection and the SCENE MANAGER (2026-12-16, round 4)

Same unit and rules as the subsection above. A temporary scene 02 was made and deleted again. Nothing was saved,
and no file on the internal storage, the USB stick or the data partitions had a newer modification time
afterwards (checked against the unit's clock). Scope `physical-unit`. Reviewed once by an independent reader, not
by the loop's critic.

- **S-F064** — On this unit, CC 0 (scene) alone did not switch the scene, but CC 0 followed by CC 32 (pattern) did;
  on the panel, a scene that does not exist could not be selected. `likely` (physical-unit, transport stopped;
  CC 0 alone once, CC 0 + CC 32 once in setup and four times in the A-F111 takes; the panel twice).
  - **Panel:** while SCENE is held, the step keys light for the scenes that exist (only step 1 in this project).
    SCENE + STEP 2 lit step 2 only while pressed, and SCENE stayed 01 (twice). This explains A-F107, where scene
    02 did not exist.
  - **SCENE MANAGER:** tapping the SCENE/PATTERN field on HOME opens it. It shows 16 scene slots, the patterns of
    the selected scene, and COPY, PASTE, DELETE, SCENE BPM and FILE. Selecting scene 1, COPY, slot 2 and PASTE
    created scene 02 with the same two patterns. Selecting slot 2, DELETE and OK on "Are you sure?" removed it.
    The binary also has the strings "COPY CURRENT SCENE TO" and "DELETE SCENE", which suggests a second route;
    it was not explored.
  - **MIDI, with scene 02 present (made before these tries):** CC 0 = 1 alone left SCENE at 01. A later CC 0 = 2
    alone also left it at 01, but scene 03 did not exist, so that try shows nothing about CC 32.
    CC 0 = 1 followed at once by CC 32 = 0 switched to scene 02, pattern 01, and CC 0 = 0 + CC 32 = 0 switched
    back. This is the order of bank select (MSB, then LSB). Whether CC 0 is held for a CC 32 that comes later,
    whether a CC 32 alone keeps the scene, and selecting a missing scene by MIDI were not tried; only CC 0 = 0 and
    1 were used with CC 32.
  - **Effect on a sounding voice:** see A-F111 in the AE ledger (the voice was cut).

### Physical unit: pattern and scene switches while playing (2026-12-16, round 5)

Same unit and rules as the subsections above (capture list in
[unit-captures-2026-12-16.md](../AE-sample-player/unit-captures-2026-12-16.md#round-5-scene-switch-while-playing-lfo-sync-modes-and-destinations)).
Step 1 of patterns 15 and 16 was programmed for the takes and cleared again (both patterns checked silent
afterwards), and the temporary scene 02 was deleted. Nothing was saved. Scope `physical-unit`. Reviewed once by an
independent reader, not by the loop's critic.

- **S-F065** — With a sharp-onset sample the double step 0 matches S-F047's model: the early copy leads the main
  attack by 48–49 samples where the lateness is 48–52, and it is absent where the lateness is 41–45. The lateness
  depends on where the switch falls, not on the sample. `likely` (physical-unit; two takes, 14 switch wraps)
  - **Setup:** the kick on track 2 (the project's settings: pitch −24, pan L10, GATE) on step 1 of patterns 15 and
    16, 120 BPM, CC 32 alternating 15/16 sent 1.5 s into a bar. Attacks by template matching (normalised
    correlation ≥ 0.997); normal wraps 88,193.2 recorder samples (one bar, recorder −68 ppm).
  - **Switch every 2 bars (9 switch wraps after the first):** wraps alternate 88,245.05 (+51.9) and 88,240.95
    (+47.8). The switch − normal residual starts 48–50 samples before the main attack and matches the attack
    shifted by −49 (for +51.9) and −48 (for +47.8) samples (normalised correlation 0.94–0.96, gain 0.51–0.57).
    With S-F047's onsets (b, o + 44) and (b + 1, 44), lateness 64 − o gives o ≈ 12 and 16: inside the
    "two onsets" branch (o ≤ 19), and the copy's lead equals 64 − o within 3 samples.
  - **Switch every 3 bars (5 switch wraps):** +41.0 (three times) and +44.9 (twice), so o ≈ 23 and 19. No early copy:
    the residual has no energy before the main attack (first rise at the attack, best-match correlation ≤ 0.64).
    o ≈ 23 is S-F047's single-onset branch (o ≥ 20); at o ≈ 19 the model's copy lasts 20 − o ≈ 1 frame, so its
    absence is expected.
  - **So S-F063's 61–62 was the S2 template:** S-F063 found the copy 61–62 samples early with S2, whose onset is
    soft. With the kick the lead matches the lateness. The "o not settled" note of S-F063 is answered for these
    cases: o differs from switch to switch and follows the switch's position in the block. The exact mapping from
    the CC's arrival to o was not modelled.
  - The alternation follows the switch spacing (2 bars: two values; 3 bars: two other values), not the sample. It
    was not separated from the switch direction (15 → 16 vs 16 → 15), which also alternates.
- **S-F066** — With the transport running, a scene switch (CC 0 + CC 32) restarts the pattern as a pattern switch
  does, and the new scene's track volume applies from the first hit after it, with no fade. `likely`
  (physical-unit; three takes)
  - **Setup:** S2 on step 1 of pattern 15 in scene 01 (track 10 volume 32) and in a temporary copy, scene 02 (volume
    56). PLAY, then CC 0 = 1 + CC 32 = 14 at a fixed host time after PLAY (in one take 0.15 s before a bar end), and
    CC 0 = 0 + CC 32 = 14 four seconds later.
  - **To scene 02:** in all three takes the pattern restarted mid-bar (44,150, 49,654 and 82,740 samples after the
    previous attack), like the first switch in S-F063. The restarted hit's gain against the first scene-01 hit was
    3.06–3.07 already in its first 20 ms window: (56/32)² = 3.06.
  - **Back to scene 01:** in two takes the restart came at the bar wrap, 50 samples late (88,243), like S-F063's
    switch wraps; in one it came one 16th after the downbeat (the downbeat's hit played at scene 02's gain 3.07 for
    ≈ 125 ms, then a scene-01 hit replaced it), as in S-F063's second case. The hits after it had gain 1.00.
  - The old voice is replaced at the restart as at any step-0 wrap; no crossfade between the scenes' volumes was
    seen. A MIDI-started voice is cut instead (A-F113 in the AE ledger).

### Static + physical unit: incoming MIDI, the leftovers (2026-12-16, round 7)

Static analysis of the 1.60 app binary (headless Ghidra on a copy of the analysed project, plus `objdump`; no
firmware bytes are reproduced here), checked against the owner's 1.60 unit: MIDI into DIN IN, both outputs into an
audio interface at line level, screen fields read from the framebuffer after each value. Every value that was
changed was set back and checked on the screen. Nothing was saved, and the machine settings file's MD5 and the
`reserve4` crash partition were unchanged before and after every run. Scope: `static` where marked, otherwise
`physical-unit`. Not reviewed by the loop's critic. Recordings, logs and screen grabs are not published.

- **S-F067** — Incoming SysEx is dropped before anything reads it, and the app has no SysEx parser. A Universal
  Identity Request is not answered. `confirmed` (static), and the unit agreed. Part of S-H017.
  - **Path (static):** all USB and DIN input arrives through JUCE's ALSA sequencer reader (`0x589c80`). That calls
    one `handleIncomingMidiMessage`, in the app's `AudioProcessorPlayerChild` (`0x1b86dc`).
    - A status mask there keeps F0 (SysEx), F7, F1, F3, F6, FE and FF (System Reset) out of the audio graph.
    - F2, F8, FA, FB and FC pass only from the port chosen as SYNC SOURCE.
    - The message translator (`MidiMessageTranslator`, read loop `0x1468a0`) skips SysEx a second time.
    - The generic dispatcher's SysEx and Program Change slots are empty functions in both receiver classes.
    - There are no manufacturer-ID or sub-ID tests, and the byte patterns of an identity request or a Pioneer
      header do not occur in the binary. So no SysEx path writes files or settings, starts an update, reboots or
      dumps.
  - **Echo (static):** every incoming message, SysEx included, is copied to a merge ring buffer for MIDI thru.
    - System messages from an input are forwarded only when SYNC SOURCE is that input, or when the DIN output
      mode is THRU (USB IN). They then go out of the USB-B port.
    - The DIN OUT writer encodes only realtime messages and SPP, so SysEx is dropped there.
    - DIN THRU (MIDI IN) is done in the kernel and was not examined.
  - **Unit:** sent on DIN IN, with the transport stopped and HOME open:
    - `F0 7E 7F 06 01 F7` (identity request, all devices);
    - `F0 7D 00 F7` (non-commercial ID);
    - `F0 7E 00 06 01 F7` (identity request, device 0).

    Results:
    - The DIN receive counter rose by 18 bytes for the 16 sent (the 2 extra bytes are not explained).
    - Nothing came back on either MIDI input of the computer, and the unit's DIN and USB transmit counters did not
      move.
    - The screen was pixel-identical before and after, and the guard checks passed.
- **S-F068** — Incoming Program Change is ignored, stopped or playing. `confirmed` (static) for the translator,
  which acts only on status 0x8n, 0x9n, 0xBn, 0xEn and 0xFn; `likely` overall. Extends S-F059.
  - **Static:** no app code outside debug text, the output filter and the empty dispatcher tests for a Program
    Change. So there is no load, discard or save path. It can be echoed in the merge modes above.
  - **Unit, stopped:** PC 5, 64 and 127 on channel 1, PC 5 and 127 on channel 9, and PC 16 on channel 16 left the
    HOME screen pixel-identical.
  - **Unit, playing (pattern 01, 120 BPM):** PC 127 on channel 1, then PC 0 and 127 on channel 9:
    - SCENE and PATTERN stayed 01, and the MIDI tracks' notes on MIDI OUT kept their 16th grid with no gap.
    - After STOP the screen was pixel-identical to before.
- **S-F069** — Value scaling of the receive CCs, read on the screen for every value 0–127 (MUTE: 0, 1, 62–65, 100
  and 127 only), against the code's formulas. `confirmed` (physical-unit, screen) where a range is given; the code formulas are `static`.
  - **Generic formula (static):** most handlers use `min + ((max − 1 − min) · v) / 127` (integer division) on the
    target's range. The table is built at `0x145990`, and one CC is applied to every track whose receive channel
    matches.
  - **Measured:**

    | CC | Field (track) | Screen value for CC v |
    |---|---|---|
    | 14 TIME STRETCH | 9 | 0–42 OFF, 43–85 RESMPL, 86–127 M.TMP (⌊3v/128⌋) |
    | 15 LOOP | 9 | 0–63 OFF, 64–127 ON |
    | 16 TRIGGER MODE | 9 | 0–63 OneShot, 64–127 GATE (only these two) |
    | 17 SEND AMOUNT | 1 | v (one to one) |
    | 18 MUTE | 1 | 0–63 off, 64–127 muted (the track button dims) |
    | 20 PITCH | 9 | (v − 64)/2 semitones; 1–16 give −24.0 and 112–127 give +24.0 (v = 0: −24.0 in the code and in one earlier single CC; the sweep's first reading was stale) |
    | 21 START | 1 (16,439 frames) | 17 grid points, k·16439/16 rounded to nearest: 0, 1027, 2055 … 15412, 16439; index ⌊16v/127⌋ |
    | 22 LOOP START | 1 | the same grid; 127 shows 16,311 (sample length − 128) |
    | 23 LENGTH | 1 | the same grid, 0 at v = 0–7 |
    | 26 VELOCITY | 1 | v |
    | 27 ATTACK | 1 | v |
    | 28 HOLD | 1 | v, and 127 shows INF |
    | 29 RELEASE | 1 | v, and 127 shows INF |
    | 54 OFFSET | 1 | −47 + ⌊94v/127⌋: 0 → −47, 64 → 0, 127 → +47 |
    | 55 RETRIGGER CNT | 1 | 1 + ⌊63v/127⌋: 1–64 |
    | 56 RETRIGGER SPD | 1 | ⌊9v/128⌋ into 1/64, 1/32T, 1/32, 1/16T, 1/16, 1/8T, 1/8, 1/4T, 1/4 (bounds 15, 29, 43, 57, 72, 86, 100, 114) |
    | 62 PHASE OFFSET | 1 | ⌊99v/127⌋: 0–99 |

  - **Agrees with the code:**
    - PITCH is 50 cents per step around 64, limited to ±2,400 cents. In TIME STRETCH M.TMP the code limits it to
      ±1,200 instead (v < 40, v > 88); not tried.
    - START, LOOP START and LENGTH index the track's slice grid (`0x32fb44`), here the default 16 slices, not raw
      frames.
    - ATTACK, HOLD and RELEASE are passed as v/127.0 and shown as v.
  - **Side effects:**
    - Raising START drags LOOP START up with it. Lowering START again leaves LOOP START where it was, so 0 →
      127 → 0 left LOOP START at 16,311; CC 22 = 0 put it back.
    - Values 1–127 of CC 16 never reach a third trigger mode.
  - **Code only (static), not tried:**
    - CC 0 stores a pending scene min(v, 15) that CC 32 applies.
    - CC 3 has an empty handler.
    - CC 120 and 123 stop the track's sound; CC 121 does nothing.
    - CC 1 and CC 64 have no special meaning (64 is FX2 parameter 2).
    - FX CCs 46–51 and 63–68 pass v/127.0 to a parameter chosen per effect type.
- **S-F070** — Incoming note-off: `8n` and `9n nn 00` act the same; OneShot ignores note-off; GATE stops at the
  note-off of the last note played; every note-on restarts the voice. `confirmed` for the GATE, overlap and
  retrigger rules (physical-unit, one take, 12 note-ons and 10 note-offs, and the code's account, `0x1467d8`,
  `static`); `likely` for OneShot (unit only). Extends S-F059.
  - **Setup:** a steady sustained loop on track 9 (LOOP ON, HOLD INF, RELEASE 24). Note 8 (any channel) and note
    48 on channel 9 both trigger it.
  - **OneShot:** the sound ran on past `8n`, past `9n 08 00` and past a note-off for note 48, until a CC 123 1.0 s
    later.
  - **GATE:** `8n` and `9n 08 00` each ended the sound 0.22 s after the note-off (release tail to −60 dBFS).
  - **Two notes on one track** (8, then 48 on channel 9):
    - Releasing 8 first left the sound playing; the later release of 48 ended it.
    - Releasing 48 first ended it at once.

    This is the code's rule: one active flag, the last note and an overlap counter per track. The last-played
    note's release stops the track; another note's release only counts the overlap down, and stops the track if
    the count is already 0.
  - **Repeated note:** three note-ons of note 8, 0.4 s apart, then one note-off. Each note-on restarted the voice
    (the first 1,500 samples reappear, normalised correlation ≥ 0.997), and the single note-off stopped it.
  - **Code:** release velocity is never read. No trigger-mode test is made in the note-off path; where OneShot
    ignores the stop was not traced.
- **S-F071** — The amp envelope's VELOCITY setting sets the voice's level, and the incoming note velocity does
  not. `likely` (physical-unit; three notes per setting, steady loop on track 9); closes the open velocity curve of
  S-F059 for this setup.
  - **Level against VELOCITY:** with notes at velocities 120, 30 and 80, the level over one loop period was
    the same within 0.1 dB for each setting (levels taken over one loop period 0.3 s after each note, timed
    from the MIDI schedule):

    | VELOCITY (CC 26) | Level |
    |---|---|
    | 127 | −10.66 dBFS |
    | 64 | −17.56 dBFS (−6.90 dB) |
    | 1 | −60.6 dBFS (−49.9 dB) |
    | 0 | silent (noise floor) |

  - Both points fit a gain of about (VELOCITY/127)^1.16–1.19 (`guess`, three points).
  - **Code (static):** the trigger passes the note velocity as event parameter 4 only when the VELOCITY setting
    is not 0. Where that parameter is used was not traced.

### Static + physical unit: the LFO's MIDI destinations and Trigger On (2026-12-16, round 8)

Same unit and rules as round 7: RAM only, nothing saved, every setting restored, guard checks before and after. The
unit's DIN MIDI OUT was captured on the computer. Code account: A-F153 (AE ledger).

- **S-F072** — The LFO's MIDI CC1/CC2 destinations transmit on the MIDI track's out channel, rate-limited and only on
  change. `confirmed` for PARAMETER 3; `likely` for the rest (physical-unit, two captures, plus the code `static`).
  - **Where they appear:** every track's DESTINATION list shows MIDI CC1 and MIDI CC2, PARAMETER 1–6. They are the
    MIDI track's CC1 and CC2 pages. On track 16 (MIDI, out channel 1), CC1 shows PITCH BEND, AFTER TOUCH, CC #7,
    CC #1, CC #2 and CC #10, all at 0.
  - **Track 16, CC1 PARAMETER 3 (CC #7), SINE, SPEED 21, DEPTH 63, Trigger, transport stopped, no notes:**
    - The unit sent `B0 07 vv` continuously.
    - vv rose 0 → 63 and back over each 0.5 s period (SPEED 21 → 498 ms by the A-F153 law), then held at 0 through
      the negative half-cycle, since nothing more is sent while the value stays the same.
    - Consecutive messages are 11.6 ms apart (8 blocks of 64 frames).
    - This fits base + int(64·value), clamped 0–127, on base 0 (code `0x14c3fc`).
  - **Track 9 (a sample track), CC1 PARAMETER 3:** nothing was sent during 12 s with notes and DEPTH changes. The
    code sends only from a MIDI track's output formatter.
  - **Track 16, CC1 PARAMETER 1 (PITCH BEND):** nothing new was sent in 3 s (one try). The code would send base +
    int(8192·value) as a 14-bit bend, but only for a parameter that holds a value. Whether the displayed 0 counts as no
    value was not resolved (`guess`).
  - **Side effects:** the LFO keeps transmitting with the transport stopped. On STOP the unit also sent CC 123 on
    channels 1–14, then 2 and 1 (as S-F058). Setting DESTINATION back to NONE stopped the output: two later 2 s
    captures were empty (a third began with a burst of CC #7 messages buffered from before, at 0.45 s, and nothing after).
- **S-F073** — Trigger On, Full and Full & Half, gave the same LFO restarts on track 16's pattern. Each of the
  track's own steps restarts the LFO, and another track's notes do not. `confirmed` for what was seen
  (physical-unit, two 4 s plays of pattern 01 at 120 BPM). The code gives the rule (`static`).
  - Read from the CC #7 stream (S-F072): each note-on of track 16 (channel 1) set the value back to the start of a
    rising sine (0–13). Track 15's notes (channel 2) in between did not, so the CC #7 value ran on through them.
  - With Full & Half the restart pattern was the same, step for step.
  - **Code:** Full takes only FULL steps (type 15); Full & Half also takes HALF steps (type 11). 1.60 code produces
    only types 15, 8 and 0 (S-F041–S-F043), so the two settings differ only on a pattern that already holds HALF
    steps (`likely`). Free mode ignores Trigger On.

### Static + physical unit: LFO → PITCH BEND / AFTER TOUCH, and MIDI NOTE (2026-12-16, round 9)

**S-F074 (unit + static): a MIDI track's LFO sends PITCH BEND and AFTER TOUCH only when that parameter's ACTIVE
button is on.** `likely` (physical-unit, one take each; the code agrees)
- **Static.** Each of the 12 CC parameters (CC1 and CC2, P1–P6) has an active flag (`pitchBendActive`,
  `afterTouchActive`, …; CC1 data +0x4c, +0x50 for P1, P2). An inactive parameter's value is forced to the sentinel
  0x7fffffff (`0x14d9a4`, and on the step path `0x14c318` / `0x14c334`). The formatter `0x14c3fc` then skips it, LFO
  included.
- **The flag** is set by `ModelInterface::setMidiCcActive` (`0x310f48`; callers toggle it, and clear it when a CC
  number changes). On the unit it is the ACTIVE button under each parameter on the MIDI CC1 page (double-tap the CC1
  tile). On track 16 only PARAMETER 3 (CC #7) was ACTIVE, which is why S-F072's PITCH BEND try sent nothing.
  Changing the base value does not set it.
- **Unit, with P1 and P2 ACTIVE.** SINE, SPEED 21, DEPTH 63, base 0:
  - LFO → P BEND sent pitch bend on channel 1: 664 messages in 8 s, one per 11.6 ms while the value changed, over
    −8,191 … +8,191 (base + int(8192·v), clamped to the 14-bit range).
  - LFO → A TOUCH sent channel aftertouch: 298 messages, 0 … 63 (base + int(64·v), clamped 0–127; the negative half
    sits at 0).
  - Both ran with the transport stopped and playing. P1 and P2 were set back to inactive afterwards.
- **MIDI NOTE (destination 1000, static):** velocity = the step's velocity + int(64·v), latched every 8th block,
  capped at 127. A negative result is set to 0, which sends a note-on with velocity 0 that receivers treat as a
  note-off. Not tried on the unit.

### Static + physical unit: incoming Start, Continue, Stop and SPP under INTERNAL sync (2026-12-17, round 11)

Same unit (1.60) and DIN MIDI path. No settings were changed for this test. SYNC SOURCE SELECT = INTERNAL, and the
project's MIDI IN CLOCK, START/STOP/CONTINUE, NOTE/CC and SONG POSITION were all ENABLE (read on the UTILITY page
afterwards). Transport stopped at 001:01:01.

- **S-F080** — Under INTERNAL sync, incoming FA, FB, FC and SPP with no clock had no visible effect, and the unit sent
  nothing back. `likely` (physical-unit, one run; screen grabs and MIDI capture; the owner's own observation did not reach this write-up).
  - **Sent:** FA at 0 s, FC at 8, FB at 14, FC at 22, SPP 8 (bar 1 beat 3) at 28, FB at 30, FC at 38. No F8 was sent.
  - **Screen:** ten grabs between 3 and 41 s were byte-identical to the grab before the run (HOME, stopped, 001:01:01).
  - **MIDI out:** nothing came back, although MIDI OUT CLOCK and START/STOP/CONTINUE were enabled. Under INTERNAL the
    unit sends FA and clock when it plays (S-F056), so it did not start.
  - **Code (static).** The realtime dispatcher (`0x1463f0`, a jump table on (status & 0xF) − 8: F8, F9, FA, FB, FC) sends FA, FB and FC on only if
    START/STOP IN (`0x11000001`) is enabled and a virtual check at `[vtable + 0x164]` of the receiving object returns 0.
    The F2 path (`0x14638c`) checks `0x11000103` here (the IN half of SPP's double gate is S-F054's). FA (`0x142c80`) arms play (state 1, waiting
    for the first F8) when CLOCK IN (`0x11000000`) is enabled, and starts at once (state 2) otherwise.
  - **What blocked it is not established.** START/STOP IN was enabled, so the `+0x164` check refused the message, or FA
    armed the transport and it waited for clock that never came. A `guess`: `+0x164` tests whether this port is the
    sync source. With CLOCK IN on, the second reading would also leave the screen unchanged. Next test: send F8 after
    FA under INTERNAL, or read the Sequencer state (+0x144) from memory during the run.

### Start followed by clock under INTERNAL sync (2026-12-17, unit round 12)

**S-F081 — (unit) Under INTERNAL sync, FA followed by MIDI clock does not start the transport either.** `likely`
(physical-unit; one run; screen, MIDI OUT and DIN counters only)
- Same unit, settings and DIN path as S-F080. FA was sent, then after 1.5 s F8 at 120 BPM for 8 s, then FC.
- The unit's DIN receive counter rose by 388 bytes (FA, the clock run and FC). The send counter stayed at 61,
  so nothing went out on MIDI OUT. One screen grab before and seven during and after were byte-identical: stopped at
  001:01:01.
- So FA followed by clock does not start the transport under INTERNAL. Whether FA was refused, or FA armed play and
  the F8s were ignored under INTERNAL (S-F080 has the dispatcher handling F8 as well as FA, FB and FC), is still open;
  the dispatcher's `[vtable + 0x164]` check (a `guess`: "is this port the sync source") could explain both. The
  Sequencer state (+0x144) was not read from memory.
- Not repeated with SYNC SOURCE set to MIDI: following clock on DIN is already S-F054, and changing the global sync
  setting might write the settings file.

### Start followed by clock with SYNC SOURCE SELECT = DIN MIDI (2026-12-18, unit round 14)

**S-F082 — (unit) With SYNC SOURCE SELECT = DIN MIDI, FA followed by MIDI clock starts the transport; the same input
did nothing under INTERNAL (S-F081).** `likely` (physical-unit; one run; screen, MIDI OUT and DIN counters)
- Same unit, DIN path and stimulus as S-F081: FA, after 1.5 s F8 at 120 BPM for 8 s, then FC. The owner set UTILITY >
  MACHINE SETTING > SYNC SOURCE SELECT from INTERNAL to DIN MIDI (encoder push) just before, and back afterwards.
- During the run the screen showed PLAY lit, a "MIDI" tag next to it, BPM greyed and the position running (grab at
  5 s: 001:04:15). On MIDI OUT the unit echoed FA, passed the clock through (48 F8 per second, i.e. 24 per quarter at
  120 BPM), sent notes from its MIDI tracks, and after FC sent CC 123 on channels 1–14, then 2 and 1 (as in S-F058). After FC it stood stopped at
  001:04:16. DIN receive counter 186 → 574.
- So the INTERNAL result of S-F081 comes from the sync-source setting, not from FA or the clock being ignored in
  general. This fits the `[vtable + 0x164]` "is this port the sync source" reading (still a `guess`: the check was
  not observed directly). It agrees with S-F054 (following clock on DIN).
- **Settings file:** changing SYNC SOURCE SELECT rewrote `/root/data/Toraiz_SP16.dat` (md5 changed, same 5,328
  bytes). Setting INTERNAL again gave the baseline md5 back exactly: only the file time changed.
