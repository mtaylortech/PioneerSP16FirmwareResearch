# tools/seq — pure-Python models of the SP-16 1.60 sequencer

Our own Python models of the sequencer of the TORAIZ SP-16 **firmware 1.60** application (`EP085_Main_R`):
the per-block clock and play head, the step-time law with nudge and swing, the tempo inputs, the
`StepData` record and its lock words, the lock and trigger-type consumers, scene/pattern switching and
arrangement advance, and one sample-track voice from trigger to output.
Each model was written from the analysis in [`../../docs/sequencer/`](../../docs/sequencer/README.md).
Each one (except `lock_persist.py`, see below) **matched the 1.60 code run in a unicorn emulator** on the cases
listed in the [findings ledger](../../research-notes/S-sequencer/findings-ledger.md): bit-exact IEEE doubles and
floats, the same dispatch events in the same order, the same receiver bytes. None of them has been compared
with a real SP-16.

**No firmware is included.** The models hold no firmware bytes, no disassembly and no decompiled code. They
contain only the constants of the algorithms (step length 0.25 QN, nudge unit 1/192 QN, clamps, the 44-sample
close fade, …) as described in the docs. Comments name the 1.60 address of the routine each step models.
Lookup tables that live in the firmware are **inputs you supply** from your own 1.60 file; they are never stored
here (see [below](#inputs-you-must-supply)).

**Licence.** Everything in `tools/seq/` is MIT ([../../LICENSE](../../LICENSE)). See also
[../../DISCLAIMER.md](../../DISCLAIMER.md).

Firmware scope: `EP085_Main_R` 1.60, 12,000,396 bytes, SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464`, image base `0x8000`.

## Quickstart (no user-supplied input)

Run from the repository root. This plays one 16-step pattern (a FULL trigger on every step of track 0) at
120 BPM, once straight and once with swing 50, and prints the audio block and sample offset at which the
Sequencer dispatches each step:

```python
# When do the 16 steps of one pattern pass fire at 120 BPM, straight and with swing 50?
import sys
sys.path.insert(0, "tools/seq")                    # run from the repository root
from seq_steps import SeqStepsModel, step_time, EMPTY_LOCK

BPM, N, BLOCK, FS = 120.0, 16, 64, 44100
pattern = {(0, s): (s, 15, EMPTY_LOCK) for s in range(N)}   # track 0: a FULL trigger on every step, no nudge lock

def one_pass(swing):
    m = SeqStepsModel(tempo=BPM, steps=N, pattern=pattern, swing_amount=swing)
    m.start()                                      # transport start: head 0 state 1
    fired = {}
    while len(fired) < N:
        _, _, events = m.block()                   # one 64-sample audio block
        for track, step, typ, offset, delta, raw in events:
            fired.setdefault(step, (m.k, offset))
    return fired

straight, swung = one_pass(0), one_pass(50)
s0 = BLOCK * straight[0][0] + straight[0][1]       # sample of step 0 (block 1, offset 0)
print("step  t(QN) sw50   block:off (sw 0)  block:off (sw 50)  ms after step 0 (sw 0 / sw 50)")
for s in range(N):
    (b0, o0), (b1, o1) = straight[s], swung[s]
    ms0 = (BLOCK * b0 + o0 - s0) * 1000.0 / FS
    ms1 = (BLOCK * b1 + o1 - s0) * 1000.0 / FS
    print("%4d  %.6f   %5d:%-2d          %5d:%-2d           %8.3f / %8.3f" %
          (s, step_time(s, swing_amount=50, seq_len=N * 0.25), b0, o0, b1, o1, ms0, ms1))
```

Output of the code above, saved to a file and run with `python3 -B` from the repository root
(Python 3.10, Linux, 2026-12-02):

```
step  t(QN) sw50   block:off (sw 0)  block:off (sw 50)  ms after step 0 (sw 0 / sw 50)
   0  0.000000       1:0               1:0               0.000 /    0.000
   1  0.291667      87:8             101:31            124.989 /  145.828
   2  0.500000     173:16            173:16            249.977 /  249.977
   3  0.791667     259:25            273:48            374.989 /  395.828
   4  1.000000     345:34            345:34            500.000 /  500.000
   5  1.291667     431:42            446:1             624.989 /  645.828
   6  1.500000     517:50            517:50            749.977 /  749.977
   7  1.791667     603:59            618:18            874.989 /  895.828
   8  2.000000     690:3             690:3             999.977 /  999.977
   9  2.291667     776:12            790:35           1124.989 / 1145.828
  10  2.500000     862:21            862:21           1250.000 / 1250.000
  11  2.791667     948:29            962:52           1374.989 / 1395.828
  12  3.000000    1034:38           1034:38           1500.000 / 1500.000
  13  3.291667    1120:46           1135:5            1624.989 / 1645.828
  14  3.500000    1206:55           1206:55           1750.000 / 1750.000
  15  3.791667    1292:63           1307:22           1874.989 / 1895.828
```

How to read it:

- A 16th lasts 0.25 QN = 125 ms = 5,512.5 samples at 120 BPM. The dispatch offset is
  `clamp(trunc(64·Δ/L), 0, 63)` inside the block that contains the step time. The truncation puts a step
  up to one sample early (124.989 ms = 5,512 samples instead of 5,512.5). See S-F010 and S-F015.
- Block 0 is the transport-start block. The clock is reset to 0 there and advances by 0 QN, so step 0 fires
  at offset 0 of block 1 (S-F007, S-F008).
- Swing 50 moves only the odd 16ths, by (50/100)·(1/12) QN = 1/24 QN = 20.833 ms. Even 16ths do not move
  (S-F013, S-F018).
- What you hear starts 44 samples after the dispatch on a sample track (`voice_trigger.py`, S-F050).

## Model index

"Imports" lists the other files of this folder a model needs. Everything else is the Python standard library
(`math`, `struct`); no numpy. The modules import each other by bare name, so run from this folder or put it on
`sys.path`.

| File | Models (1.60) | Findings | Inputs it needs | Imports | Page |
|---|---|---|---|---|---|
| `seq_clock.py` | Per-block clock: `ClockManager` (tempo setter, pending cell, Nudger, 60…220 clamp), `FlexibleClockGenerator`/`SimpleClockGenerator` (accumulated ppq), `PlayHeadManager` (18 heads, loop wrap, 16th index, 24-ppqn tick); the Sequencer's in-block test, Δ and sample-offset helpers | S-F007–S-F011, S-F027, S-F029 | none | none | [clock-and-transport.md](../../docs/sequencer/clock-and-transport.md), [tempo.md](../../docs/sequencer/tempo.md) |
| `seq_steps.py` | Sequencer step path: `step_time` (0.25 QN grid + nudge + swing), `swing_offset`, the 3-step candidate window (`collect`, `window_fires`), dispatch order, `SeqStepsModel` (clock + pattern → dispatch events per block, with per-block swing / nudge / length schedules) | S-F010–S-F025 | none | `seq_clock` | [step-timing-and-swing.md](../../docs/sequencer/step-timing-and-swing.md), [nudge.md](../../docs/sequencer/nudge.md) |
| `seq_tempo.py` | `TapModel` (TapBPMDetector), BPM/QUANTIZE encoder step (coarse/fine, float32), tap → setTempo request, the tempo the FX processors see | S-F026–S-F030 | none | `seq_clock` | [tempo.md](../../docs/sequencer/tempo.md) |
| `stepdata.py` | `prj::StepData` (152-byte record): header, `checkValidity`, lock-word packing, the OnlyIndex / AsFloat / AsIndex / FX accessor families with their VFP float32 rounding, step-matrix and `Steps` blob offsets | S-F032–S-F035 | FX sub-slot table `T` (FX accessors only); juce::Range per index (AsIndex accessors only) | none | [stepdata-and-locks.md](../../docs/sequencer/stepdata-and-locks.md) |
| `paramlocks.py` | Lock consumers: dispatcher `0x199ae0` → PlayerParameterManager, LfoProcessor, TrackUnit, MIDI formatter (layer 1); PPM trigger-apply `0x15f5cc` + voice start → PlayerUnit setter calls (layer 2); `MEANING` table of every ParamIndex | S-F036–S-F040 | none (receiver buffers are fixtures you pass) | `stepdata` | [stepdata-and-locks.md](../../docs/sequencer/stepdata-and-locks.md) |
| `trigtypes.py` | Trigger types 0/8/9/10/11/12/15 at every consumer: dispatcher incl. FX-lock forwarding and mute substitution, LFO / MIDI / Insert-FX / TrackUnit trigger slots, PPM apply, `processStep` retrigger record; `effects()` summary per type | S-F041–S-F043 | FX sub-slot table `T` (only for steps with FX locks) | `stepdata`, `paramlocks` | [trigger-types.md](../../docs/sequencer/trigger-types.md) |
| `pattern_switch.py` | `SwitchModel`: ScenePatternSwitcher + Synchronizer quantise latch (1/16, beat, bar, pattern, off), pollPending, the head reset and switch window in the Sequencer, the double step 0, SectionSequencer arrangement advance and stop | S-F044–S-F048 | none | `seq_clock`, `seq_steps` | [patterns-scenes-arrangement.md](../../docs/sequencer/patterns-scenes-arrangement.md) |
| `voice_trigger.py` | One sample-track voice: PPM latch (last dispatch in a block wins) → PlayerUnit render → `Amplifier` (attack / hold / release / 44-sample close), FULL / HALF / RELEASE laws, idle early return | S-F049–S-F051 | the three envelope tables and time scales (**required**; read from your own 1.60 file) | `verify/lib/sp16img.py` (only in `load_tables`) | [voice-triggering.md](../../docs/sequencer/voice-triggering.md) |
| `lock_persist.py` | **Work in progress (S-H012, not a confirmed finding).** Locks after the trigger: apply / persist / revert per family (PPM, LFO, TrackUnit, Insert-FX manager, MIDI); `Track` = one track's receivers over dispatches and blocks | none yet (S-H012 in progress) | FX tables `T` and `TS` | `stepdata`, `paramlocks`, `trigtypes` | [voice-triggering.md](../../docs/sequencer/voice-triggering.md) |

### How each model was validated

All counts are from the findings ledger; "real code" means the 1.60 routine run in the single-function unicorn
emulator of [`verify/`](verify/README.md). An independent critic re-ran every comparison and added its own cases.

| File | Validation (emulated 1.60 code vs the model) |
|---|---|
| `seq_clock.py` | Real ClockManager / Nudger / clock generators / PlayHeadManager ctors and processBlocks: 4,900 blocks at 120 / 93.7 / 174 / 60.5 / 133.33 BPM plus a tempo change, a 250 → 220 clamp and a transport run, 0 mismatching blocks (S-F008). Loop lengths 1.0 / 3.0 / 3.25 / 4.0 QN × 3 tempos × 3,000 blocks, 0 mismatches (S-F009). Tempo setter + pending cell in the real chain: 78,263 blocks, 14,239 dispatch events, 0 mismatching blocks (S-F029). |
| `seq_steps.py` | 24,576 direct calls of the real `stepTime` `0x19401c`, 0 mismatches (S-F012). Real chain ClockManager → PlayHeadManager → Sequencer: 78,919 blocks, 11,845 dispatch events identical in order, plus every block range, candidate list and 3,544,771 step times (S-F014); swing 57,558 blocks / 9,501 events (S-F019); nudge 53,490 blocks / 9,059 events (S-F023) and mid-play changes 29,642 blocks / 4,505 events (S-F025); 0 mismatches. |
| `seq_tempo.py` | Encoder step: 144 cases; tap detector: 71 taps in 11 sequences; 0 mismatches (S-F028). FX tempo: 1,470 events bit-exact (S-F030). |
| `stepdata.py` | 68,143 real 1.60 accessor calls, 0 mismatches; the same calls through the 1.50 code identical (S-F033). Record layout and `checkValidity` from the real ctors (S-F032). |
| `paramlocks.py` | Dispatcher → receivers 3,000 cases and real PPM apply → 17 intercepted PlayerUnit setters 3,000 cases, 0 mismatches; critic 8,000 more (S-F036, S-F037). MIDI formatter incl. the real default loader (S-F038). |
| `trigtypes.py` | Real dispatcher + receiver trigger slots 2,800 cases, real PPM apply 2,100 cases, real `processStep` on a real Sequencer 1,400 cases, 0 mismatches; critic 6,300 more (S-F043). |
| `pattern_switch.py` | Real switcher + Synchronizer + ScenePatternManager + PlayHeadManager + Sequencer in the real chain order: 272 requests, 848,760 blocks, 14,346 dispatches bit-exact (S-F046); arrangement 3 section lists × 2 tempos, 79,495 blocks, 94 section changes, 1,770 dispatches (S-F048). |
| `voice_trigger.py` | Real PPM + PlayerUnit + Amplifier: 480 cases, and 144 through the real sample reader path, every raw output bit equal (S-F050); 112 multi-trigger cases, 320 random schedules, 128 closing-law cases, critic 600 more, 0 mismatches (S-F051). Domain: pitch 0, loop off, PPM mode 0, infinite hold, linear curves. |
| `lock_persist.py` | Research cycle 012: 600 random sequences (3,043 dispatches) and a real-Sequencer end-to-end run (64 dispatched steps), 0 mismatching blocks. The hypothesis (S-H012) is still open: the critic's objections were answered but the result has not been reconciled into the ledger. Use it as a draft. |

## Using a model

```python
import sys; sys.path.insert(0, "tools/seq")
import seq_clock, seq_steps

ch = seq_clock.SeqChain(tempo=120.0, steps=16)
ch.phm.set_state(0, 1)                    # head 0 playing (the Sequencer's transport start does this)
for k in range(3):
    start, end, L = ch.block(64)          # head-0 range of this block, in quarter notes
    print(k, start, end, L)            # 0 0.0 0.0 0.0 / 1 0.0 0.00290249… / 2 0.00290249… 0.00580498…

print(seq_steps.step_time(5, lock10=12, swing_amount=100))   # step 5, nudge lock +12/192 QN, swing 100 -> 1.375
```

Traps that carry over from the firmware:

- **Block 0 advances nothing.** The 0 → 1 transition of head 0 resets the clock to 0 in that block; time
  starts moving in the next block (S-F007).
- **L is accumulated, not computed.** The block length in QN is the difference of two accumulated ppq values,
  which differs from n·BPM/(60·fs) by a few ulps. Use `seq_clock` rather than a closed form if you need
  bit-exact offsets (S-F008).
- **Changes land in the next block.** Tempo, swing, nudge and length changes made between blocks k−1 and k are
  read by block k (S-F019, S-F025, S-F029). Swing and nudge changes can double-fire or drop a step; the models
  reproduce that.
- **Length lag.** If the pattern length changes without the Sequencer's own setter, the play head wraps at the
  new length in that block, while the step window uses the old length until the block tail (S-F016).
  `SeqStepsModel(steps=callable)` models this.
- **Lock words are 22-bit.** Values outside the 22-bit range wrap; AsFloat values outside ±1 wrap
  (1.5 → −1,048,578). The models do the same (S-F033).
- **One latch per track per block.** `voice_trigger.Player.dispatch` overwrites the latch; only the last
  dispatch before the render counts (S-F051).

## Inputs you must supply

These are firmware data. They are **not included and must not be added here.** Read them from your own copy of
the 1.60 application (check its SHA-256
`3d1392a61323e73ea4f2fddef8fe9e0142add7a6f6fab79ab0eb0d5396555464` against
[docs/firmware-reference.md](../../docs/firmware-reference.md) first). Never commit that file.

| Input | Used by | How to pass it | Without it |
|---|---|---|---|
| Envelope time table at `0x8a8a08` (attack +0x240, hold/release +0x440, 128 floats each), the two time scales and the volume-law literals of `0x3492f8` | `voice_trigger.py` | `voice_trigger.load_tables(path)`; `path=None` uses `$SP16_APP`, else `tools/seq/target/EP085_Main_R_fw160`. SHA-256 checked. Needs `pip install capstone lief` (it uses `verify/lib/sp16img.py`) | the Amplifier cannot be built (`KeyError`); nothing else in the folder needs it |
| FX sub-slot table `T` (72 signed bytes, `0x8ab198`): FxParamIndex → sub-slot 0…5 | `stepdata.fx_*`, `trigtypes.dispatch` for steps with FX locks, `lock_persist` | a list of 72 ints. Its values are given in S-F034 ([findings ledger](../../research-notes/S-sequencer/findings-ledger.md)); type them in or read them from your file | non-FX accessors and steps without FX locks work |
| juce::Range per index for the AsIndex accessors | `stepdata.as_index` / `get_as_index` / `fx_as_index` / `fx_get_index` | dicts `{(idx, b): (lo, hi)}`. ParamIndex 5–8 are given in S-F033 ((0, 128); idx 8 writer b = 1 → (0, 12), reader always (0, 12)); the 49 FX cases are read from your file (the verifier `verify/H007_stepdata_layout.py` emulates the range functions) | raw OnlyIndex / AsFloat accessors work |
| Insert-manager sub-slot table `TS` (72 entries) | `lock_persist.ifpm_s6` | a list of 72 ints, read from your file (`verify/H012_lock_persist.py` does this) | FX lock storage in `lock_persist` cannot run |

## What the models do not cover

The limits are stated on each doc page. In short:

- **Sync.** Internal sync only (ClockManager mode 4). MIDI clock / Pro DJ Link slave paths are not modelled
  (S-H016). The not-running clock-generator branch of `seq_clock.FlexClock` differs from the code and is not
  validated (S-F008).
- **Block size and rate.** 64-sample blocks at 44.1 kHz, as the device runs.
- **Retrigger and realtime input.** `seq_steps` assumes locks 11/12 (retrigger) empty and no pending realtime
  pad hits (S-H013). `trigtypes.process_step` covers the stopped path of `processStep` only.
- **Voice.** `voice_trigger.py` covers pitch 0, loop off, PPM mode 0, infinite hold and linear curves; no LFO
  modulation, time-stretch modes, scene crossfade or sample end (S-F050). PPM time-stretch modes 1/2 are open
  (S-H033).
- **Not modelled.** MIDI note-off timing (S-H015), PlayHeadManager heads 1–17 (S-H022), the LFO lock block
  downstream of the switch (S-H032), old project-format step readers (S-H030).

Docstrings mention research cycle numbers (`cycle 007`, `kb/cycles/…`) and harness section names (E1, SC2) of
the research workspace. Those logs are not published; the conclusions are in the docs and the findings ledger.

## Verifying against the firmware

The "matched" claims come from running the real 1.60 machine code, one function or one small object graph at a
time, in the unicorn emulator, with the device's own 1.60 `libm.so.6` and `libgcc_s.so.1`. Harnesses drove the
original routines and the Python models with the same inputs and compared every output, event and receiver byte.

Those harnesses are published as reference code in [`verify/`](verify/README.md). They only run with your own
copy of the 1.60 application (and, for one script, the 1.50 application). To check a model yourself without
them:

1. Obtain and decode 1.60 yourself (see [tools/decode/](../decode/)). Verify the `EP085_Main_R` hash.
2. Load it in an emulator at its ELF virtual addresses (image base `0x8000`). Map the 1.60 libm and libgcc and
   resolve the imports the routine reaches (memory allocation and copies, `fmod`, `trunc`).
3. Build the object with its real constructor (addresses on each doc page), then call the routine the model
   names in its comments. Doubles and floats are passed in **core registers**: the app uses the soft-float
   calling convention.
4. Feed the same inputs to the model and compare the outputs as raw IEEE bits.
