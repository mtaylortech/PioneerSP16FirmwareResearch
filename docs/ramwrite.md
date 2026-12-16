# Changing the running application's memory (tempo write, code patch)

On 2026-12-15/16 a physical SP-16 on firmware 1.60 was changed **while it ran**, from a Mac, through `/proc/<pid>/mem` over the
[netdbg](../tools/netdbg/README.md) root shell:

1. a **data write**: the project tempo set by writing one double into the ClockManager's pending-tempo cell, stopped and while playing;
2. a **code patch**: one 4-byte instruction changed, so that the step-key playhead lit magenta instead of grey, then reverted.

Nothing was attached to the process (no ptrace, no strace, no gdb), nothing was written to flash, and the application was never
restarted. Both changes live only in that process's memory: a restart or power cycle undoes them. The owner of the unit approved each
change before it was made and reported what the unit showed. Findings: **P-F74–P-F77** in the
[control-panel findings ledger](../research-notes/P-control-panel/findings-ledger.md). Tools: [tools/ramwrite/](../tools/ramwrite/README.md).

The same technique was then used for a larger, reversible code change: a one-word hook plus a 248-byte trampoline in the
application's input path, which lets a computer press buttons, turn encoders and tap the touchscreen of a running unit
(P-F78–P-F82): [input-injection.md](input-injection.md).

> **Read [DISCLAIMER.md](../DISCLAIMER.md) first.** Writing to a running process's memory can crash it, and a wrong address in the
> wrong process could do worse. The tools check before they write, but they cannot know what *you* point them at.

## 1. The tempo, as data (P-F74, P-F75)

### Finding the value the sequencer uses

- **The Pro DJ Link tempo is a different value.** The `NetworkManager` keeps its own link tempo (the field that moved to 97.0 in the
  [Pro DJ Link test](prodjlink.md)). It is an input, not the project tempo.
- **Differential search.** Every 4-byte-aligned encoding of 120 (f32, f64, BPM×100, BPM×1000) in the app's heap and anonymous mappings:
  **734 hits**. The owner then set 121 on the unit (sync source INTERNAL) and all 734 were read again: **27 now read 121**.
- **Who owns them** (vtable words in front of each hit, against [symbols/classes-1.60.csv](../symbols/classes-1.60.csv), and the
  offsets in [sequencer/tempo.md](sequencer/tempo.md)):

| Owner | What | Notes |
|---|---|---|
| `prj::ProjectData` | `projectBpm`, the authoritative value (S-F026) | 0x48 after the matched vtable word, where the static docs say +0x50 |
| `ClockManager` (vtable `0x860ebc`) | `+0xc8`/`+0xd0`/`+0xd8` working copies; **`+0xe0` the pending cell** (0.0); `+0xa0`/`+0xa8` the clamp bounds 60.0/220.0 | as in [tempo.md](sequencer/tempo.md#the-setter-and-the-pending-cell-s-f027) |
| `Sequencer` | its tempo copy | 0x270 after the vtable word (docs: +0x278; the same 8-byte shift) |
| near `LfoProcessor` / `AssignableUnit` | 16 copies 0x1a0 apart | per-track LFO tempo |
| no vtable nearby | 6 copies (f32 and f64) | probably UI / display |

None of the copies is written directly. Every tempo control goes through the ClockManager setter, which clamps the value and parks it
in the **pending cell**. The next `ClockManager::processBlock` writes it into `projectBpm` and refreshes the copies (S-F027). Writing
the pending cell is what the BPM encoder does, and the app's own code then propagates the value.

### The write

[`tempo_write.py`](../tools/ramwrite/tempo_write.py) finds the ClockManager at run time (vtable word plus the 60/220 bounds, exactly one
candidate), requires the pending cell to be 0.0 and the request to be within 60–220, then writes one double. Any failed check aborts
with nothing written.

| | Result |
|---|---|
| **Stopped**: 121 → 100 → 120 | each request was consumed, and `projectBpm` and the ClockManager copies changed, within the first 50 ms read-back. The owner's screen showed **BPM 100.0**, then switched to 120.0 a second or two later, when the restore was written, without touching the unit |
| **Playing** (4-bar pattern): 120 → 100 → 120 | playhead step time 125 ms → 150 ms → 125 ms (frame-sampled 120–140 / 130–160 ms); one 16-step pass 8.0 s → 9.6 s. Both changes landed mid-pass with no step skipped or repeated, and the owner heard **no click or stutter** |
| Health | same pid throughout; all 32 threads S/R; UIThread about 440 wakes/s, as before the writes |

This confirms on hardware what the emulator showed (S-F029): a tempo change applies on the next audio block, and the play position does
not jump. *Not tested:* a write with the sync source on PRO DJ LINK or MIDI clock. Those paths copy the master's tempo into
`projectBpm` every block, so a write would probably be overwritten at once.

### Alternating 100 / 200 BPM at every bar-1 wrap (P-F77)

At the owner's request: while the 4-bar pattern played, [`bar_switch.py`](../tools/ramwrite/bar_switch.py) ran on the unit.
- It watched the app's output frame at about 200 Hz.
- On each move of the bar-position LEDs from bar 4 to bar 1, it wrote the next tempo: 100, 200, 100, … 10 writes in all.
- Before every write it re-checked the same guards as `tempo_write.py`.

| | Result |
|---|---|
| Write timing | each write within **0–1 ms** of the bar-1 LED appearing in the frame; consumed by the app **4–6 ms** later |
| 100 BPM passes (4 bars) | 9.570–9.585 s (exact 9.6 s); steps 150 ms |
| 200 BPM passes | 4.814–4.816 s (exact 4.8 s); steps 75 ms |
| Order | the playhead never skipped or repeated a step |
| **First step of the bar after a switch** | 100 → 200: **89–91 ms** (steady 75). 200 → 100: **118–121 ms** (steady 150). The same in all 4–5 repeats of each direction; steps 2 onward are at the new tempo |
| Health | same pid; 32 threads S; UIThread about 400 wakes/s afterwards |
| The owner's ears | **200 → 100 sounded smooth; 100 → 200 seemed a little jittery** (an impression, not a measurement) |

**The hybrid first step.** The first step after each switch is part old tempo and part new. If the change takes effect x ms into the step:
- 100 → 200 gives 75 + x/2;
- 200 → 100 gives 150 − x.

Both measured lengths give **x ≈ 30 ms**. That x is the delay from the bar's first step to the new tempo:
- the frame lag (the LED appears in a frame up to one 15 ms frame after the bar starts);
- the 4–6 ms until the write is consumed;
- the edge of the bar-1 LED, which is itself a frame event.

So in absolute terms both directions get the same ~30 ms of old tempo. Relative to the step, though, it is not symmetric:
- 100 → 200: a 75 ms step stretched by about 15 ms (+20 %), on the first note of the faster tempo;
- 200 → 100: a 150 ms step shortened by about 30 ms (−20 %).

That stretched first step at the faster tempo is a plausible match for what the owner heard as jitter on 100 → 200. It is an inference, not a measured audio fact.

**What the panel data can and cannot show.**
- The frames are sent at about 66 Hz, so every LED time is quantised to about **15 ms**. This sets the ±15 ms spread of single step lengths (61–91 ms around 75).
- The first-step lengths repeat to ±1–2 ms across 9 switches. So the hybrid step is systematic, not frame noise.
- The frames show when the app *displays* a step, not when it *triggers* the sound. Audio-side effects cannot be seen here, so the panel data cannot rule them out: voice retrigger, sample tails cut or overlapping, the effects' tempo-synced parameters re-syncing.
- Ruling them out needs an audio recording of the output.

**Doing it without the hybrid step.** Write the new tempo just *before* the wrap instead of reacting to it. For example, on the last step of bar 4, timed from the known step length, so that it is consumed at the boundary. Not yet tried.

**A mistake in the run.** The version that ran wrote the restore value (120) straight after the 10th switch. So the last 200 BPM phase lasted only about 60 ms: 9 full alternations, a blip, then 120. `bar_switch.py` now uses the last of the N writes as the restore, at a wrap. That change has been syntax-checked on the unit but not run.


## 2. A code patch: the magenta playhead (P-F76)

**The site.** While the sequencer plays, the step key at the play position shows grey. In `SequenceModeStepController` getColor
(`0x1e2320`):

```
1e2408..1e2424  v = byte[0x932000] / table[0x868ae0 + idx]   ; table 4,3,2,1, idx from the brightness setting (47): 74 at full, 18 at level 1
1e2428  add  r0, sp, #40
1e242c  mov  r1, r5        ; red   = v
1e2430  mov  r2, r5        ; green = v     <-- patched: 05 20 a0 e1  ->  00 20 a0 e3  (mov r2, #0)
1e2434  mov  r3, r5        ; blue  = v
1e2438  bl   0x55f6d4      ; colour ctor (r,g,b, min 0, max 74)
```

`sp+40` is read only by the playhead branch (`0x1e27b4`), which copies it to the step at the current play position. This is the
`[74,74,74]` playhead of P-F49. `r5` stays unchanged for the code after it. Changing `r1` or `r3` instead would give cyan or yellow.
The colour constructor's `mov r3, #74` at `0x55f6e4` looks like the obvious target, but it is every colour's maximum: do not patch it.

**The write.** [`code_patch.py`](../tools/ramwrite/code_patch.py) checks that the address is 4-aligned and inside the `r-x` mapping of
`EP085_Main_R`, and that the 4 bytes there equal the expected original. Then it makes one `write()` to `/proc/<pid>/mem`. The unit's text
was first compared with the 1.60 file (identical at `0x1e2428`–`0x1e2437`; the text is mapped from file offset 0 at `0x8000`).

| | Result |
|---|---|
| Apply | read back `00 20 a0 e3`; app healthy |
| Playing, patched | 398 playhead values of **(18,0,18)** across all 16 step keys; no grey playhead. The owner: "a purple color" |
| Revert | read back `05 20 a0 e1`; the unit's bytes again equal the file |
| Playing, reverted | 257 playhead values of **(18,18,18)**, no magenta. REC on/off changed only the REC LED, and the pattern was unchanged |

**I-cache.** The patched instruction ran at its next call, and the reverted one did too: no stale instruction was ever seen. On ARM, a
`/proc/<pid>/mem` write goes through `access_process_vm` → `copy_to_user_page` → `flush_ptrace_access`, which makes the I-cache coherent
for an executable mapping. The Cortex-A9 broadcasts that maintenance to the other cores. This is the path that debuggers' breakpoints
rely on. The behaviour above fits it; the kernel's source was not checked. The write breaks copy-on-write on one private page of the
process, so **the file on the unit is not modified**.

## Method notes

- **The write cannot be torn.** It is an aligned 8-byte double, consumed by the audio thread, or an aligned 4-byte instruction, which another core
  fetches either old or new. The only failure mode is a wrong value or a wrong address, and the guards exist for that.
- **Check the effect independently.** Each test was recorded with
  [`out_capture.sh`](../tools/netdbg/mac/out_capture.sh) (the output frames the app sends to the panel) and checked against the owner's
  own report. The output frames are the ground truth for the LEDs.
- **Revert path first.** Each change was planned with its undo (the original bytes or value, or a restart) before it was approved.
